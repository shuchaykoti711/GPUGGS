"""Were GPUs free while jobs waited? Every Helios window, from the recorded times only.

    python studies/why_waiting/run.py       # about 15 seconds after the Helios download

Same 251 windows as studies/helios. Writes results/windows.csv and results/summary.json.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from statistics import median

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "helios"))
from run import DAY, MIN_JOBS, SPAN, archive, load, rows, window_starts  # noqa: E402

from gpuggs.waiting import Pool, split  # noqa: E402

CLUSTERS = ("Venus", "Earth", "Saturn", "Uranus")
BUSY = 100      # job-hours waited


def analyse(cluster: str) -> list[dict]:
    z, out = archive(), []
    capacity = list(rows(z, cluster, "cluster_gpu_number.csv"))
    for vc, log in load(z, cluster).items():
        sizes = [int(r[vc]) for r in capacity]
        for day in window_starts(sizes):
            lo, mid, hi, gpus = (day - SPAN) * DAY, day * DAY, (day + SPAN) * DAY, sizes[day]
            before = sum(lo <= r.job.submit < mid for r in log)
            # Jobs too large for the pool are not scored, but their GPUs count as taken.
            scored = [r for r in log if not (mid <= r.job.submit < hi and r.job.gpus > gpus)]
            pool = Pool(log, [(0, gpus)])
            w = split(scored, [(0, gpus)], mid, hi, pool)
            if min(before, sum(w.jobs)) < MIN_JOBS:
                continue
            used = [u for t, u in zip(pool.times, pool.used) if mid <= t < hi]
            out.append(dict(
                cluster=cluster, vc=vc, first_day=capacity[day]["date"], gpus=gpus, jobs=sum(w.jobs), delayed=sum(w.delayed),
                waited_h=sum(w.waited), free_h=sum(w.free), waited_one_h=w.waited[0], free_one_h=w.free[0], big_jobs=w.big,
                big_room=w.big_room, big_at_once=w.big_at_once, may_wait_before=w.hidden, peak_gpus=max(used, default=0)))
    return out


def by_pool(windows, value, draws=4000):
    """A 95% range from drawing whole pools again, since windows from one pool are related."""
    pools = defaultdict(list)
    for w in windows:
        pools[w["cluster"], w["vc"]].append(w)
    pools, rng = list(pools.values()), Random(0)
    got = sorted(value([w for p in rng.choices(pools, k=len(pools)) for w in p]) for _ in range(draws))
    return [got[int(.025 * draws)], got[int(.975 * draws)]]


def share(windows) -> float:
    return sum(w["free_h"] for w in windows) / sum(w["waited_h"] for w in windows)


def summarise(windows) -> dict:
    waited = [w for w in windows if w["waited_h"] > 0]
    busy = [w for w in windows if w["waited_h"] >= BUSY]
    each = lambda ws: median(share([w]) for w in ws if w["waited_h"] >= BUSY)
    mostly = lambda ws: sum(share([w]) >= .5 for w in ws if w["waited_h"] >= BUSY) / sum(w["waited_h"] >= BUSY for w in ws)
    big = [w for w in windows if w["big_jobs"] >= 20]
    return dict(windows=len(windows), with_waits=len(waited), pools=len({(w["cluster"], w["vc"]) for w in windows}),
                waited_h=sum(w["waited_h"] for w in waited), free_share=share(waited), free_share_range=by_pool(waited, share),
                by_cluster={c: share([w for w in waited if w["cluster"] == c]) for c in CLUSTERS},
                busy=len(busy), busy_median=each(busy), busy_median_range=by_pool(busy, each),
                busy_mostly_free=sum(share([w]) >= .5 for w in busy), busy_mostly_free_share=mostly(busy),
                busy_mostly_free_range=by_pool(busy, mostly),
                enough_big_jobs=len(big), may_wait_before=sum(w["may_wait_before"] for w in windows),
                over_pool_size=sum(w["peak_gpus"] > w["gpus"] for w in windows))


if __name__ == "__main__":
    archive()       # download once, before the parallel part
    with ProcessPoolExecutor(4) as pool:
        windows = [w for part in pool.map(analyse, CLUSTERS) for w in part]
    out = summarise(windows)
    (HERE / "results").mkdir(exist_ok=True)
    with open(HERE / "results/windows.csv", "w", newline="") as f:
        w = csv.DictWriter(f, windows[0].keys())
        w.writeheader()
        w.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in windows)
    (HERE / "results/summary.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
