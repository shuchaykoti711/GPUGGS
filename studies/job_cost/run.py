"""What does one job cost everyone else? The method is in plan.md.

    python studies/job_cost/run.py          # about two minutes on 8 cores, after the Helios download

Writes results/jobs.csv and results/summary.json.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

from gpuggs.fixes import Window
from gpuggs.jobcost import added, largest, total_wait

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("which_fix", HERE.parent / "which_fix/run.py")
study = sys.modules["which_fix"] = importlib.util.module_from_spec(spec)      # so workers can find it by name
spec.loader.exec_module(study)

LARGEST = 8
ALMOST_NOTHING = .05        # hours of waiting for others, per GPU-hour used


def costs(row: dict, w: Window) -> list[dict]:
    """One row for each of the largest jobs of a window."""
    everyone, out = total_wait(w, "easy"), []
    for n, i in enumerate(largest(w, LARGEST), 1):
        j = w.jobs[i]
        used, more = j.gpus * j.runtime / 3600, added(w, i, "easy")
        out.append({k: row[k] for k in ("cluster", "vc", "first_day")} | dict(
            pool_gpus=w.gpus, rank=n, gpus=j.gpus, gpu_hours=used, added_h=more, per_gpu_hour=more / used,
            share=more / everyone))
    return out


def summarise(table: list[dict]) -> dict:
    def top(t):
        best = {}
        for r in t:
            key = r["cluster"], r["vc"], r["first_day"]
            best[key] = max(best.get(key, r["share"]), r["share"])
        return median(best.values())

    def at(share):
        return lambda t: sorted(r["per_gpu_hour"] for r in t)[min(len(t) - 1, int(share * len(t)))]

    measures = {"almost_nothing": lambda t: sum(r["per_gpu_hour"] < ALMOST_NOTHING for r in t) / len(t),
                "typical": lambda t: median(r["per_gpu_hour"] for r in t), "p90": at(.9), "costliest_share": top}
    return {"jobs": len(table), "windows": len({(r["cluster"], r["vc"], r["first_day"]) for r in table}),
            "below_zero": sum(r["added_h"] < 0 for r in table),
            **{k: {"value": f(table), "range": study.by_pool(table, f)} for k, f in measures.items()}}


def finish(table: list[dict]) -> None:
    out = summarise(table)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/summary.json").write_text(json.dumps(out, indent=1) + "\n")
    with open(HERE / "results/jobs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, table[0].keys())
        w.writeheader()
        w.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in table)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    study.archive()
    with ProcessPoolExecutor(8) as pool:
        tasks = [t for part in pool.map(study.candidates, ("Venus", "Earth", "Saturn", "Uranus")) for t in part]
        finish([r for part in pool.map(costs, *zip(*tasks)) for r in part])
