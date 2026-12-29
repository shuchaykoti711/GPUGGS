"""Does each fix also finish jobs sooner? Adds the running time that sharing costs to the waiting in results/windows.csv.

    python studies/which_fix/total.py       # under a minute, after run.py

Uses the same draws as run.py and replays nothing again. Writes results/total.json.
"""
from __future__ import annotations

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path
from random import Random
from statistics import mean

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
study = import_module("which_fix.run")      # the Helios study also has a run.py


def added(task: tuple[str, list[tuple[str, str]]]) -> dict:
    """For each period, the hours of running that sharing adds to the scored jobs."""
    cluster, periods = task
    z, out = study.archive(), {}
    capacity = list(study.rows(z, cluster, "cluster_gpu_number.csv"))
    days = {r["date"]: i for i, r in enumerate(capacity)}
    for vc, log in study.load(z, cluster).items():
        for first in [d for v, d in periods if v == vc]:
            day = days[first]
            w = study.window(log, day * study.DAY, (day + study.SPAN) * study.DAY, int(capacity[day][vc]))
            got = out[cluster, vc, first] = {"jobs": len(w.jobs) - w.warm}
            for share in study.SHARES:
                for slower in study.SLOWER:
                    draws = []
                    for d in range(study.SHARE_DRAWS):
                        rng = Random(" ".join(map(str, (cluster, vc, first, "share", share, d))))
                        jobs = study.share_gpus(w, share, slower, rng)[0]
                        draws.append(sum(b.runtime - a.runtime for a, b in zip(w.jobs[w.warm:], jobs[w.warm:])) / 3600)
                    got[f"share_{share:.0%}_{slower}x"] = mean(draws)
    return out


if __name__ == "__main__":
    with open(HERE / "results/windows.csv", newline="") as f:
        table = list(csv.DictReader(f))
    tasks = [(c, [(r["vc"], r["first_day"]) for r in table if r["cluster"] == c]) for c in dict.fromkeys(r["cluster"] for r in table)]
    with ProcessPoolExecutor(4) as pool:
        extra = {k: x for part in pool.map(added, tasks) for k, x in part.items()}
    assert all(int(r["jobs"]) == extra[r["cluster"], r["vc"], r["first_day"]]["jobs"] for r in table)
    out = {}
    for key in json.loads((HERE / "results/summary.json").read_text())["fixes"]:
        saved = [float(r["now"]) - float(r[key]) for r in table]
        run = [extra[r["cluster"], r["vc"], r["first_day"]].get(key, 0) for r in table]
        out[key] = dict(waiting_saved_h=round(sum(saved)), running_added_h=round(sum(run)), sooner_h=round(sum(saved) - sum(run)),
                        periods_later=sum(a < b for a, b in zip(saved, run)))
    (HERE / "results/total.json").write_text(json.dumps(out, indent=1) + "\n")
    for k, x in out.items():
        print(f"{k:18} waiting {x['waiting_saved_h']:8,} h saved, running {x['running_added_h']:7,} h added, "
              f"{x['sooner_h']:8,} h sooner, later in {x['periods_later']}")
