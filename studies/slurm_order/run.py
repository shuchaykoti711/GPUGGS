"""Does a Slurm-style order match a real cluster better than arrival order? The method is in plan.md.

    python studies/slurm_order/run.py       # downloads 885 MB once and keeps the 2 MB it needs, then takes seconds

Writes results/periods.csv and results/summary.json.
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
import tarfile
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

from slurm import CLASSIC, FAIR_TREE, Priority, past_use, slurm_order

from gpuggs import Job, error_factor, simulate
from gpuggs.backtest import Record, window_jobs

HERE = Path(__file__).parent
DATA = HERE / "data"            # ignored by Git
URL = "https://zenodo.org/records/18668107/files/{}.tsv.tar.gz?download=1"
MD5 = dict(zip([f"{m:02}" for m in range(1, 13)], """
84e22be249b6925373c7dda24180f6ef 29dc925482245dc2c567e971ab63edf4 d54cfa27924b0a59dce60ef676b31bca
97c43a6d5cd308b46d13cfe6ba29428a a870eb9d3e5a780c0c02c9b31430725d 62cf0a87c3ea8db16136180a44cc7a73
fa98f8e04c54eef56bd86e14eb77f6b8 428e7945d04532624ba666d244c1c50f 0b4b854ad2fdf5051156a68f087d3694
89b02ddedba25fe19eb3a694419434ca c7bc7e3e17e80564c02d89b009ab6111 842faef2a21649ce6005ea4296cc97c3""".split()))
HOUR, DAY = 3600, 86400
PARIS = ZoneInfo("Europe/Paris")
date = lambda month, day: datetime(2024, month, day, tzinfo=PARIS)
MAINTENANCE = (date(3, 12), date(6, 25), date(9, 17), date(12, 3))
FIRST, LAST = date(1, 1) + timedelta(28), datetime(2025, 1, 1, tzinfo=PARIS)
GPUS_EACH = 4                   # in one machine
AGE, FAIR, LONGEST, HALF, EVERY = 1500, 1000, 4 * DAY, 7 * DAY, 300     # from the paper
VERSIONS = {f"{m}, by {who}": (m, who) for m in (CLASSIC, FAIR_TREE) for who in ("user", "account")}
ARRIVAL = "arrival order"


def fetch(month: str) -> None:
    """Keep the gpu partition of one month. The archive is read as a stream and never unpacked."""
    out, archive = DATA / f"{month}.csv", DATA / f"{month}.tsv.tar.gz"
    if out.exists():
        return
    DATA.mkdir(exist_ok=True)
    if not archive.exists():
        print(f"downloading {archive.name}")
        part = archive.with_suffix(".part")
        with urllib.request.urlopen(URL.format(month)) as r, part.open("wb") as f:
            shutil.copyfileobj(r, f)
        part.rename(archive)
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "md5").hexdigest() != MD5[month]:
            raise SystemExit(f"{archive} is not the published file. Delete it and run this again.")
    with tarfile.open(archive, "r|gz") as t:
        for item in t:
            if item.isfile() and Path(item.name).name == f"{month}.tsv":
                lines = csv.reader((x.decode() for x in t.extractfile(item)), delimiter="\t", quoting=csv.QUOTE_NONE)
                head = next(lines)
                rows = [r for r in lines if r[head.index("partition")] == "gpu"]
    with out.open("w", newline="") as f:
        csv.writer(f).writerows([head, *rows])


def load() -> list[tuple[Record, str, list[str]]]:
    """Every job that held GPUs, with its account and its machines."""
    out, seen = [], set()
    for month in MD5:
        with (DATA / f"{month}.csv").open(newline="") as f:
            for r in csv.DictReader(f):
                if r["start"] == "NULL" or r["allocgpus"] in ("NULL", "0") or int(r["elapsed"]) <= 0 or r["jobid"] in seen:
                    continue
                seen.add(r["jobid"])
                job = Job(int(r["eligible"]), int(r["elapsed"]), int(r["allocgpus"]), int(r["timelimit"]), r["user"])
                out.append((Record(job, max(int(r["start"]), int(r["eligible"]))), r["account"], r["hostnames"].split(",")))
    return sorted(out, key=lambda x: (x[0].job.submit, x[0].start))


def machines(log) -> dict[str, tuple[float, float]]:
    """The first start and the last end on each machine."""
    out: dict[str, tuple[float, float]] = {}
    for r, _, hosts in log:
        for h in hosts:
            a, b = out.get(h, (r.start, r.end))
            out[h] = min(a, r.start), max(b, r.end)
    return out


def size_at(seen: dict, a: float, b: float) -> int:
    return GPUS_EACH * sum(x < b and y > a for x, y in seen.values())


def periods(seen: dict) -> Iterator[tuple[datetime, datetime, int]]:
    """About 14 days each, with no maintenance day in it and one pool size."""
    midnight = lambda t: datetime.fromtimestamp(t, PARIS).replace(hour=0, minute=0, second=0)
    added = {midnight(a) for a, _ in seen.values() if a > FIRST.timestamp()}
    gone = {midnight(b) + timedelta(1) for _, b in seen.values() if b < (LAST - timedelta(7)).timestamp()}
    cuts = sorted({FIRST, LAST, *MAINTENANCE, *(d for d in added | gone if FIRST < d < LAST)})
    for a, b in zip(cuts, cuts[1:]):
        if a in MAINTENANCE or a in added:
            a += timedelta(1)
        days = (b - a).days
        if days < 7:
            continue
        n = max(1, round(days / 14))
        edges = [a + timedelta(days * i // n) for i in range(n)] + [b]
        for lo, hi in zip(edges, edges[1:]):
            yield lo, hi, size_at(seen, lo.timestamp(), hi.timestamp())


def replay(log: list[Record], begin: float, end: float, gpus: int, method: str | None, users: set) -> list[tuple[int, float, float]]:
    """(GPUs, real wait, replayed wait) of each job handed in during the period."""
    jobs, sources, warm, _ = window_jobs(log, begin, end, gpus)
    if method is None:
        got = simulate(jobs, gpus, "easy")
    else:
        past = past_use([(r.job.user, r.job.gpus, r.start, r.end) for r in log if r.start < begin], begin, HALF)
        got = slurm_order(jobs, gpus, Priority(AGE, FAIR, LONGEST, HALF, method, EVERY), since=[r.job.submit for r in sources],
                          running=sum(r.start < begin for r in sources[:warm]), past=past, users=users)
    return [(j.gpus, r.wait, w) for j, r, w in list(zip(jobs, sources, got.waits))[warm:]]


GROUPS = {"all": lambda g: True, "one-GPU": lambda g: g == 1, "multi-GPU": lambda g: g > 1}


def score(rows: list[tuple[int, float, float]]) -> dict:
    out = {}
    for who, belongs in GROUPS.items():
        real, sim = [r for g, r, _ in rows if belongs(g)], [s for g, _, s in rows if belongs(g)]
        if real:
            out[who] = {"jobs": len(real), "real_h": mean(real) / HOUR, "replayed_h": mean(sim) / HOUR,
                        "factor": error_factor(mean(sim), mean(real))}
    return out


def summary(table: list[dict], which) -> dict:
    out = {}
    for version in (ARRIVAL, *VERSIONS):
        out[version] = {}
        for who in GROUPS:
            f = [r[version][who]["factor"] for r in table if which(r) and who in r[version]]
            out[version][who] = {"periods": len(f), "typical_miss": median(f), "within_2x": sum(x <= 2 for x in f) / len(f)}
    return out


def main() -> None:
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(fetch, MD5))
    log = load()
    seen = machines(log)
    by = {"user": [r for r, _, _ in log], "account": [replace(r, job=replace(r.job, user=a)) for r, a, _ in log]}
    everyone = {who: {r.job.user for r in rows} for who, rows in by.items()}
    table = []
    for a, b, gpus in periods(seen):
        lo, hi = a.timestamp(), b.timestamp()
        row = {"first_day": f"{a:%Y-%m-%d}", "days": (b - a).days, "gpus": gpus,
               ARRIVAL: score(replay(by["user"], lo, hi, gpus, None, set()))}
        row |= {v: score(replay(by[who], lo, hi, gpus, m, everyone[who])) for v, (m, who) in VERSIONS.items()}
        table.append(row)
    half = len(table) // 2
    for i, r in enumerate(table):
        r["half"] = "first" if i < half else "second"
    first, second = (summary(table, lambda r, h=h: r["half"] == h) for h in ("first", "second"))
    pick = min(VERSIONS, key=lambda v: first[v]["all"]["typical_miss"])
    new, old = second[pick]["all"], second[ARRIVAL]["all"]
    better = new["typical_miss"] < old["typical_miss"] and new["within_2x"] >= old["within_2x"]
    out = {"jobs": len(log), "users": len(everyone["user"]), "accounts": len(everyone["account"]),
           "machines": {h: [f"{datetime.fromtimestamp(t, PARIS):%Y-%m-%d}" for t in x] for h, x in sorted(seen.items())},
           "periods": len(table), "picked_on_first_half": pick, "better": better,
           "all": summary(table, lambda r: True), "first_half": first, "second_half": second}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/summary.json").write_text(json.dumps(out, indent=1) + "\n")
    with (HERE / "results/periods.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["first_day", "days", "gpus", "half", "order", "jobs", "group", "real_h", "replayed_h", "factor"])
        for r in table:
            for v in (ARRIVAL, *VERSIONS):
                for who, x in r[v].items():
                    w.writerow([r["first_day"], r["days"], r["gpus"], r["half"], v, x["jobs"], who,
                                *(f"{x[k]:.4f}" for k in ("real_h", "replayed_h", "factor"))])
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
