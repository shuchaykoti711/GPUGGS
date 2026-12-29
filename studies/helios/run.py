"""Can the engine reproduce recorded waits when it is given the real arrivals?

    python studies/helios/run.py            # downloads 36 MB once, then takes about a minute

Window rules match the capacity-change study: at least 28 days of constant capacity on each
side of the window start, and at least 100 GPU jobs in the 28 days before and after it.
Only the 28 days after are scored. All 251 windows are written out, including bad ones.
"""
from __future__ import annotations

import csv
import hashlib
import io
import sys
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from random import Random
from statistics import mean, median

from gpuggs import Job, error_factor
from gpuggs.backtest import Record, replay_window, with_history_estimates

HERE = Path(__file__).parent
URL = "https://raw.githubusercontent.com/S-Lab-System-Group/HeliosData/master/data.zip"
SHA256 = "3d22a5f6c0ae669e2fcbfe4200fa9c48664507bc397c677bad8f085222c032ac"
ORIGIN, DAY, SPAN, MIN_JOBS = datetime(2020, 4, 1), 86400, 28, 100
POLICIES = ("fcfs", "easy", "easy_oracle")


def archive() -> zipfile.ZipFile:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data.zip"
    if not path.exists():
        print("downloading Helios (CC BY 4.0)...")
        path.write_bytes(urllib.request.urlopen(URL).read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{path} does not match the expected checksum")
    return zipfile.ZipFile(path)


def rows(z, cluster, name):
    with z.open(f"data/{cluster}/{name}") as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8"))


def seconds(text: str) -> int:
    d = datetime.fromisoformat(text) - ORIGIN
    return d.days * DAY + d.seconds


def load(z, cluster) -> dict[str, list[Record]]:
    pools = defaultdict(list)
    for r in rows(z, cluster, "cluster_log.csv"):
        g, d = int(r["gpu_num"]), int(r["duration"])
        if g > 0 and d > 0 and int(r["queue"]) >= 0:
            s = seconds(r["submit_time"])
            pools[r["vc"]].append(Record(Job(s, d, g, user=r["user"]), s + int(r["queue"])))
    for log in pools.values():
        log.sort(key=lambda r: r.job.submit)
    return pools


def window_starts(sizes: list[int]):
    edges = [0, *(i for i in range(1, len(sizes)) if sizes[i] != sizes[i - 1]), len(sizes)]
    edges[-1] = min(len(sizes), 180)      # jobs are recorded up to September 27
    for a, b in zip(edges, edges[1:]):
        if sizes[a] > 0:
            yield from range(a + SPAN, b - SPAN + 1, SPAN)


def analyse(z) -> list[dict]:
    out = []
    for cluster in ("Venus", "Earth", "Saturn", "Uranus"):
        capacity = list(rows(z, cluster, "cluster_gpu_number.csv"))
        for vc, log in load(z, cluster).items():
            sizes = [int(r[vc]) for r in capacity]
            log = with_history_estimates(log)
            for day in window_starts(sizes):
                lo, mid, hi = (day - SPAN) * DAY, day * DAY, (day + SPAN) * DAY
                before = sum(lo <= r.job.submit < mid for r in log)
                scored = [r for r in log if mid <= r.job.submit < hi and r.job.gpus <= sizes[day]]   # as in replay_window
                if min(before, len(scored)) < MIN_JOBS:
                    continue
                ratios = [r.job.estimate / r.job.runtime for r in scored]
                row = dict(cluster=cluster, vc=vc, first_day=capacity[day]["date"], gpus=sizes[day], jobs=len(scored),
                           recorded_mean_min=mean(r.wait for r in scored) / 60,
                           recorded_delayed=mean(r.wait > 60 for r in scored),
                           estimate_too_short=mean(x < 1 for x in ratios), estimate_ratio_median=median(ratios))
                for p in POLICIES:
                    b = replay_window(log, mid, hi, sizes[day], p)
                    row[f"{p}_mean_min"] = mean(b.simulated) / 60
                    row[f"{p}_delayed"] = mean(w > 60 for w in b.simulated)
                    row[f"{p}_factor"] = error_factor(mean(b.simulated), mean(b.recorded))
                    row["too_large"] = b.too_large
                row["zero_wait_factor"] = error_factor(0, row["recorded_mean_min"] * 60)
                out.append(row)
        print(cluster, "done:", len(out), "windows so far")
    return out


def interval(windows, key, draws=4000):
    """Resample whole pools, since windows from one pool are related."""
    pools = defaultdict(list)
    for w in windows:
        pools[w["cluster"], w["vc"]].append(w[key])
    pools, rng = list(pools.values()), Random(0)
    meds = sorted(median(x for p in rng.choices(pools, k=len(pools)) for x in p) for _ in range(draws))
    return meds[int(.025 * draws)], meds[int(.975 * draws)]


def summarise(windows) -> list[dict]:
    out = []
    for name, info in (("fcfs", "submission"), ("easy", "submission"), ("easy_oracle", "hindsight"), ("zero_wait", "none")):
        key = f"{name}_factor"
        lo, hi = interval(windows, key)
        out.append(dict(method=name, information=info, windows=len(windows), median_factor=median(w[key] for w in windows),
                        ci_low=lo, ci_high=hi, within_2x=mean(w[key] <= 2 for w in windows),
                        beats_zero_wait=mean(w[key] < w["zero_wait_factor"] for w in windows),
                        worst_factor=max(w[key] for w in windows)))
    return out


def write(name, table):
    with open(HERE / "results" / name, "w", newline="") as f:
        w = csv.DictWriter(f, table[0].keys())
        w.writeheader()
        w.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in table)


if __name__ == "__main__":
    windows = analyse(archive())
    table = summarise(windows)
    write("windows.csv", windows)
    write("summary.csv", table)
    for r in table:
        print(f"{r['method']:12} {r['information']:10} median {r['median_factor']:.2f}x "
              f"({r['ci_low']:.2f}-{r['ci_high']:.2f})  within 2x {r['within_2x']:.0%}  "
              f"beats zero-wait {r['beats_zero_wait']:.0%}  worst {r['worst_factor']:.0f}x")
    print(f"estimates shorter than the true runtime: {mean(w['estimate_too_short'] for w in windows):.0%} of jobs (window average)")
