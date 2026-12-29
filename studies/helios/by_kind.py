"""Can a good match over all jobs hide a bad one for one-GPU or multi-GPU jobs?

    python studies/helios/by_kind.py        # about a minute, after the Helios download

Uses the 28 day windows of run.py where the average job really waited at least 10 minutes.
"""
from __future__ import annotations

from statistics import mean

from run import DAY, SPAN, archive, load, rows, window_starts, write

from gpuggs.backtest import replay_window, with_history_estimates
from gpuggs.diagnose import FEW, MATCH
from gpuggs.reliability import MANY, ONE, by_size

WAITED = 600        # seconds, on average


def analyse(z) -> list[dict]:
    out = []
    for cluster in ("Venus", "Earth", "Saturn", "Uranus"):
        capacity = list(rows(z, cluster, "cluster_gpu_number.csv"))
        for vc, log in load(z, cluster).items():
            sizes, log = [int(r[vc]) for r in capacity], with_history_estimates(log)
            for day in window_starts(sizes):
                lo, mid, hi = (day - SPAN) * DAY, day * DAY, (day + SPAN) * DAY
                scored = [r for r in log if mid <= r.job.submit < hi and r.job.gpus <= sizes[day]]
                if min(sum(lo <= r.job.submit < mid for r in log), len(scored)) < 100:
                    continue
                b = replay_window(log, mid, hi, sizes[day], "easy")
                if mean(b.recorded) < WAITED:
                    continue
                jobs, real, replayed = [0, 0], [0.0, 0.0], [0.0, 0.0]
                for r, a, x in zip(scored, b.recorded, b.simulated):
                    k = r.job.gpus > 1
                    jobs[k] += 1
                    real[k] += a / 3600
                    replayed[k] += x / 3600
                off = {r["who"]: r["factor"] for r in by_size(jobs, real, replayed)}
                out.append(dict(cluster=cluster, vc=vc, first_day=capacity[day]["date"], one_jobs=jobs[0], many_jobs=jobs[1],
                                factor=off["All jobs"], one_factor=off.get(ONE), many_factor=off.get(MANY)))
    return out


if __name__ == "__main__":
    table = analyse(archive())
    write("by_kind.csv", table)
    good = [r for r in table if r["factor"] <= MATCH]
    both = [r for r in good if min(r["one_jobs"], r["many_jobs"]) >= FEW]
    hidden = [r for r in both if max(r["one_factor"], r["many_factor"]) > MATCH]
    print(f"{len(table)} windows with an average wait of 10 minutes or more. {len(good)} match within {MATCH:g}x over all jobs.")
    print(f"{len(both)} of those have at least {FEW} jobs of each kind. In {len(hidden)}, one kind is off by more than {MATCH:g}x.")
