"""Smallest jobs first: how much less waiting, and who waits longer for it? The method is in plan.md.

    python studies/which_fix/orders.py      # about a minute on 8 cores, after the Helios download

Writes results/orders.csv and results/orders.json.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from gpuggs import simulate
from gpuggs.fixes import Window
from gpuggs.smallest import smallest_first

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("which_fix", HERE / "run.py")
study = sys.modules["which_fix"] = importlib.util.module_from_spec(spec)      # so workers can find it by name
spec.loader.exec_module(study)

RULES = {
    "now": None,
    "smallest_24h": {},
    "smallest": {"patience": None},
    "shortest_24h": {"size": lambda job, believed: believed},
    "backfill_only": {"patience": None, "reserve_oldest": True},
    "smallest_24h_known": {"known": True},
}


def order(row: dict, w: Window) -> dict:
    """Total hours waited, hours waited by jobs that need a quarter of the pool, and the longest wait, for each rule."""
    out = dict(row)
    del out["now"]
    big = [j.gpus * 4 >= w.gpus for j in w.jobs[w.warm:]]
    out["big_jobs"] = sum(big)
    for name, rule in RULES.items():
        got = simulate(w.jobs, w.gpus, "easy") if rule is None else smallest_first(w.jobs, w.gpus, **rule)
        waits = [x / 3600 for x in got.waits[w.warm:]]
        out |= {name: sum(waits), f"{name}_big": sum(x for x, b in zip(waits, big) if b), f"{name}_longest": max(waits)}
    return out


def summarise(table: list[dict]) -> dict:
    more = lambda key: lambda t: sum(r[key + "_big"] for r in t) / sum(r["now_big"] for r in t) - 1
    return {"windows": len(table), "now_longest_h": max(r["now_longest"] for r in table), "rules": {
        k: study.effect(table, k) | {"big": more(k)(table), "big_range": study.by_pool(table, more(k)),
                                     "longest_h": max(r[k + "_longest"] for r in table),
                                     "longer_longest": sum(r[k + "_longest"] > r["now_longest"] for r in table)}
        for k in RULES if k != "now"}}


def finish(table: list[dict]) -> None:
    out = summarise(table)
    (HERE / "results/orders.json").write_text(json.dumps(out, indent=1) + "\n")
    with open(HERE / "results/orders.csv", "w", newline="") as f:
        w = csv.DictWriter(f, table[0].keys())
        w.writeheader()
        w.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in table)
    span = lambda x: f"({x[0]:.0%} to {x[1]:.0%})"
    for k, x in out["rules"].items():
        print(f"{k:20} total {x['total']:5.1%} {span(x['total_range'])}  typical {x['typical']:5.1%} {span(x['typical_range'])}  "
              f"worse {x['worse']}  big jobs {x['big']:+.0%} {span(x['big_range'])}  longest {x['longest_h']:,.0f} h")


if __name__ == "__main__":
    study.archive()
    with ProcessPoolExecutor(8) as pool:
        tasks = [t for part in pool.map(study.candidates, ("Venus", "Earth", "Saturn", "Uranus")) for t in part]
        finish(list(pool.map(order, *zip(*tasks))))
