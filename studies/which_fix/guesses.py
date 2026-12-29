"""Does a different run time guess change how much smallest jobs first helps? The method is in plan.md.

    python studies/which_fix/guesses.py     # about a minute on 8 cores, after the Helios download

Writes results/guesses.json.
"""
from __future__ import annotations

import json
from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from statistics import mean, median

from orders import HERE, study

from gpuggs.fixes import split_waits, window
from gpuggs.smallest import smallest_first

DAY = 86400.0
GUESSES = {             # how many past run times, what is made of them, and whether the GPU count is matched first
    "longest_5": (5, max, True),
    "longest_5_any": (5, max, False),
    "median_5": (5, median, True),
    "mean_2": (2, mean, True),
    "mean_2_any": (2, mean, False),
}


def guess(records: list, recent: int, rule, match: bool) -> list:
    """The records with another estimate. Only jobs that ended by the submission are used."""
    ended = sorted(records, key=lambda r: r.end)
    ends, past, out, seen = [r.end for r in ended], defaultdict(list), {}, 0
    for r in sorted(records, key=lambda r: r.job.submit):
        upto = bisect_right(ends, r.job.submit)
        for old in ended[seen:upto]:
            past[old.job.user, old.job.gpus].append(old.job.runtime)
            past[old.job.user, None].append(old.job.runtime)
        seen = max(seen, upto)
        known = (match and past.get((r.job.user, r.job.gpus))) or past.get((r.job.user, None))
        out[id(r)] = replace(r, job=replace(r.job, estimate=float(rule(known[-recent:])) if known else DAY))
    return [out[id(r)] for r in records]


def replay(cluster: str) -> list[dict]:
    """Every kept window of one cluster, under each guess."""
    kept, z, out = study.candidates(cluster), study.archive(), []
    dates = [r["date"] for r in study.rows(z, cluster, "cluster_gpu_number.csv")]
    logs = study.load(z, cluster)
    for vc in dict.fromkeys(row["vc"] for row, _ in kept):
        rows = [dict(row) for row, _ in kept if row["vc"] == vc]
        for name, rule in GUESSES.items():
            log = guess(logs[vc], *rule)
            for row in rows:
                day = dates.index(row["first_day"])
                w = window(log, day * study.DAY, (day + study.SPAN) * study.DAY, row["gpus"])
                (one, many), pay = split_waits(w, smallest_first(w.jobs, w.gpus).waits)
                row |= {name: one + many, f"{name}_big": pay.big}
        out += rows
    return out


if __name__ == "__main__":
    study.archive()
    with ProcessPoolExecutor(4) as pool:
        table = [r for part in pool.map(replay, ("Venus", "Earth", "Saturn", "Uranus")) for r in part]
    big = lambda k: {"big_h": sum(r[k + "_big"] for r in table)}
    out = {"windows": len(table), "guesses": {k: study.effect(table, k) | big(k) for k in GUESSES}}
    (HERE / "results/guesses.json").write_text(json.dumps(out, indent=1) + "\n")
    for k, x in out["guesses"].items():
        print(f"{k:14} total {x['total']:5.1%} ({x['total_range'][0]:.0%} to {x['total_range'][1]:.0%})  typical {x['typical']:5.1%}  "
              f"worse {x['worse']}  big jobs {x['big_h']:,.0f} h")
