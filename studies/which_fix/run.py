"""Which fix shortens the queue most? The method is in plan.md.

    python studies/which_fix/run.py         # about 6 minutes on 8 cores, after the Helios download

Writes results/windows.csv, results/summary.json and research.json.
"""
from __future__ import annotations

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from statistics import mean, median

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent / "helios"), str(HERE.parent / "why_waiting")]
from run import DAY, MIN_JOBS, SPAN, archive, load, rows, window_starts  # noqa: E402

from gpuggs import error_factor  # noqa: E402
from gpuggs.backtest import with_history_estimates  # noqa: E402
from gpuggs.fixes import GROWTH, IDLE_DRAWS, SHARE_DRAWS, Window, growth, share_gpus, stop_idle, waits, window  # noqa: E402

BUSY = 100              # job-hours waited in the replay
WON_BACK = (.03, .06)
SHARES, SLOWER = (.25, .5, .75), (1.0, 1.2, 1.5, 1.8)
BANDS = ((0, .02), (.02, .1), (.1, .3), (.3, 1.01))


def candidates(cluster: str) -> list[tuple[dict, Window]]:
    z, out = archive(), []
    capacity = list(rows(z, cluster, "cluster_gpu_number.csv"))
    for vc, log in load(z, cluster).items():
        sizes, log = [int(r[vc]) for r in capacity], with_history_estimates(log)
        for day in window_starts(sizes):
            lo, mid, hi = (day - SPAN) * DAY, day * DAY, (day + SPAN) * DAY
            w = window(log, mid, hi, sizes[day])
            if min(sum(lo <= r.job.submit < mid for r in log), len(w.real)) < MIN_JOBS:
                continue
            now = sum(waits(w, w.jobs, w.gpus, "easy"))
            if now >= BUSY and error_factor(now * 3600 / len(w.real), mean(w.real)) <= 2:
                new = w.jobs[w.warm:]
                one = sum(j.runtime for j in new if j.gpus == 1) / sum(j.gpus * j.runtime for j in new)
                out.append((dict(cluster=cluster, vc=vc, first_day=capacity[day]["date"], gpus=w.gpus, jobs=len(new),
                                 one_gpu_share=one, now=now), w))
    return out


def replay(row: dict, w: Window, slower: float | None, draw: int) -> dict:
    """One draw of sharing at one slowdown, or without a slowdown, everything else."""
    total = lambda jobs, gpus=w.gpus, policy="easy": sum(waits(w, jobs, gpus, policy))
    rng = lambda *key: Random(" ".join(map(str, (row["cluster"], row["vc"], row["first_day"], *key))))
    if slower:
        # The same jobs share at every slowdown, so the slowdown is the only difference.
        return {f"share_{share:.0%}_{slower}x": total(share_gpus(w, share, slower, rng("share", share, draw))[0], w.gpus * 2)
                for share in SHARES}
    out, work = {}, sum(j.gpus * j.runtime for j in w.jobs[w.warm:])
    for target in WON_BACK:
        draws = [stop_idle(w, target, rng("idle", target, d)) for d in range(IDLE_DRAWS)]
        got = [total(jobs) for jobs, _ in draws]
        key = f"idle_{target:.0%}"
        out |= {key: mean(got), f"{key}_won": mean(s for _, s in draws) / work, f"{key}_draws": got}
    out |= dict(limits=total(w.jobs, policy="easy_oracle"), strict=total(w.jobs, policy="fcfs"))
    return out | {f"grow_{g:.0%}": total(w.jobs, w.gpus + growth(w.gpus, g)) for g in GROWTH}


def by_pool(table: list[dict], value, draws: int = 2000) -> list[float]:
    """A 95% range from drawing whole pools again, since windows from one pool are related."""
    pools: dict = {}
    for r in table:
        pools.setdefault((r["cluster"], r["vc"]), []).append(r)
    pools, rng, got = list(pools.values()), Random(0), []
    for _ in range(draws):
        x = value([r for p in rng.choices(pools, k=len(pools)) for r in p])
        if x is not None:
            got.append(x)
    got.sort()
    return [got[int(.025 * len(got))], got[int(.975 * len(got))]]


def ranks(xs: list[float]) -> list[float]:
    order, out = sorted(range(len(xs)), key=xs.__getitem__), [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in order[i:j + 1]:
            out[k] = (i + j) / 2
        i = j + 1
    return out


def correlation(table: list[dict], key: str) -> float | None:
    """Spearman, between the one-GPU jobs' share of GPU time and the drop in waiting."""
    a, b = ranks([r["one_gpu_share"] for r in table]), ranks([1 - r[key] / r["now"] for r in table])
    ma, mb = mean(a), mean(b)
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb) ** .5 if va and vb else None


def effect(table: list[dict], key: str) -> dict:
    total = lambda t: 1 - sum(r[key] for r in t) / sum(r["now"] for r in t)
    typical = lambda t: median(1 - r[key] / r["now"] for r in t) if t else None
    return dict(total=total(table), total_range=by_pool(table, total), typical=typical(table), typical_range=by_pool(table, typical),
                worse=sum(r[key] > r["now"] for r in table))


def summarise(table: list[dict]) -> dict:
    fixes = {k: effect(table, k) for k in table[0] if k.startswith(("idle", "share", "limits", "grow", "strict"))
             and not k.endswith(("_won", "_draws"))}
    now = sum(r["now"] for r in table)
    for target in WON_BACK:
        key = f"idle_{target:.0%}"
        draws = sorted(1 - sum(r[key + "_draws"][d] for r in table) / now for d in range(IDLE_DRAWS))
        fixes[key] |= dict(won_back=mean(r[key + "_won"] for r in table), draws=[draws[0], draws[-1]])
    within = lambda t, lo, hi: [r for r in t if lo <= r["one_gpu_share"] < hi]
    sharing = {}
    for key in (k for k in fixes if k.startswith("share")):
        typical = lambda t: median(1 - r[key] / r["now"] for r in t) if t else None
        sharing[key] = dict(correlation=correlation(table, key), correlation_range=by_pool(table, lambda t: correlation(t, key)))
        sharing[key]["bands"] = [
            dict(one_gpu_share=[lo, min(hi, 1)], windows=len(b), typical=typical(b), worse=sum(r[key] > r["now"] for r in b),
                 typical_range=by_pool(table, lambda t: typical(within(t, lo, hi))))
            for lo, hi in BANDS for b in [within(table, lo, hi)]]
    main = "share_75%_1.2x"
    clusters = {c: correlation([r for r in table if r["cluster"] == c], main) for c in dict.fromkeys(r["cluster"] for r in table)}
    return dict(windows=len(table), pools=len({(r["cluster"], r["vc"]) for r in table}), now_h=now, fixes=fixes, sharing=sharing,
                correlation_by_cluster=clusters)


if __name__ == "__main__":
    archive()           # download once, before the parallel part
    with ProcessPoolExecutor(8) as pool:
        tasks = [t for part in pool.map(candidates, ("Venus", "Earth", "Saturn", "Uranus")) for t in part]
        # Small pieces, so one overloaded window does not hold up the rest.
        parts = [(i, x, d) for x in (*SLOWER[::-1], None) for i in range(len(tasks)) for d in range(SHARE_DRAWS if x else 1)]
        done = list(pool.map(replay, *zip(*((*tasks[i], x, d) for i, x, d in parts))))
    table = []
    for i, (row, _) in enumerate(tasks):
        mine = [(x, got) for (k, x, _), got in zip(parts, done) if k == i]
        shared = {key: mean(got[key] for y, got in mine if y == x) for x in SLOWER for key in next(g for y, g in mine if y == x)}
        rest = next(g for x, g in mine if not x)
        table.append(row | {k: shared[k] for k in (f"share_{s:.0%}_{x}x" for s in SHARES for x in SLOWER)} | rest)
    out = summarise(table)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/summary.json").write_text(json.dumps(out, indent=1) + "\n")
    for r in table:
        for key in [k for k in r if k.endswith("_draws")]:
            del r[key]
    with open(HERE / "results/windows.csv", "w", newline="") as f:
        w = csv.DictWriter(f, table[0].keys())
        w.writeheader()
        w.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in table)
    print(out["windows"], "windows from", out["pools"], "pools,", round(out["now_h"]), "job-hours")
    for k, x in out["fixes"].items():
        print(f"{k:18} total {x['total']:7.1%} ({x['total_range'][0]:.0%} to {x['total_range'][1]:.0%})  typical {x['typical']:6.1%} "
              f"({x['typical_range'][0]:.0%} to {x['typical_range'][1]:.0%})  worse {x['worse']}",
              f"won back {x['won_back']:.2%}, draws {x['draws'][0]:.1%} to {x['draws'][1]:.1%}" if "draws" in x else "")
    for k, x in out["sharing"].items():
        print(k, f"r {x['correlation']:.2f} ({x['correlation_range'][0]:.2f} to {x['correlation_range'][1]:.2f})",
              *(f"| {b['windows']}: {b['typical']:.0%} ({b['typical_range'][0]:.0%} to {b['typical_range'][1]:.0%}), up {b['worse']}"
                for b in x["bands"]))
    print({c: round(x, 2) for c, x in out["correlation_by_cluster"].items()})
