"""The numbers behind the pictures on the How it works page. precompute.py writes them, and tests/test_how.py checks them."""
import csv
import json
from pathlib import Path

from gpuggs.diagnose import start
from gpuggs.economics import monthly_payment
from gpuggs.fixcost import gain
from gpuggs.importer import read_log
from gpuggs.scenario import DEFAULT
from gpuggs.synthetic import Workload, generate

ROOT = Path(__file__).parents[2]
LENGTHS = (("Under 10 min", 1 / 6), ("10 min to 1 h", 1), ("1 to 4 h", 4), ("4 to 12 h", 12), ("12 to 24 h", 24), ("1 to 3 days", 72),
           ("Over 3 days", float("inf")))
METHODS = (("easy_oracle_factor", "Backfill, true run times (hindsight)"),
           ("easy_factor", "Backfill, run times estimated from past jobs"),
           ("fcfs_factor", "First come, first served"), ("zero_wait_factor", "Assume nobody waits"))


def lengths():
    """Share of jobs and of GPU time by run time, in 30 years of made-up jobs from the example pool."""
    w = DEFAULT["workload"]
    jobs = generate(Workload(gpus=DEFAULT["pool"]["gpus"], load=w["load"], days=30 * 365, median_runtime=w["median_runtime_h"] * 3600,
                             sigma=w["sigma"], max_runtime=w["max_runtime_h"] * 3600, gpu_mix=tuple(map(tuple, w["gpu_mix"]))), 1)
    rows, low, work = [], 0, sum(j.gpus * j.runtime for j in jobs)
    for name, high in LENGTHS:
        here = [j for j in jobs if low <= j.runtime / 3600 < high]
        rows.append({"name": name, "jobs": round(len(here) / len(jobs), 3),
                     "time": round(sum(j.gpus * j.runtime for j in here) / work, 3)})
        low = high
    return rows


def month():
    """One GPU at the example prices: what each part adds to the monthly cost."""
    o = DEFAULT["ownership"]
    r, years = o["discount_rate"], o["years"]
    pay = lambda x: round(monthly_payment(x, r, years), 2)
    return {"price": pay(o["price"]), "resale": pay(o["price"] * o["resale_share"] / (1 + r) ** years),
            "running": pay(sum(o["yearly_cost"] / (1 + r) ** (t - .5) for t in range(1, years + 1)))}


def fixes():
    """The Blocked line example."""
    f = json.loads((ROOT / "web/src/generated/examples/example-line.json").read_text())["diagnosis"]["fixes"]
    ends = lambda r: [round(gain(e), 3) for e in r["ends"]] if r.get("guess") else [round(gain(r), 3)]
    return [{"name": r["name"], "new": r["gpus"] > 0, "gain": ends(r)} for r in f["rows"] + f["could"] if r["id"] != "small_known"]


def guesses():
    """Every guess replayed on a test log, and the bar a fix without new GPUs has to reach."""
    d, _ = start(read_log((ROOT / "tests/logs/clean.txt").read_text()), json.dumps({"gpus": 32}))
    for _ in d.steps():
        pass
    f = d.view()["fixes"]
    by = {r["id"]: r for r in f["rows"] + f["could"]}
    return {"bar": round(.9 * max(gain(r) for r in f["rows"] if r["gpus"]), 3),
            "idle": [{"at": e["at"], "gain": round(gain(e), 3)} for e in by["idle"]["ends"]],
            "share": [{"at": e["at"], "gain": [{"slower": x["slower"], "gain": round(gain(x), 3)} for x in e["slowed"]]}
                      for e in by["share"]["ends"]]}


def helios():
    """Average waits in minutes, recorded and simulated, and how many windows were how far off."""
    with open(ROOT / "studies/helios/results/windows.csv") as file:
        rows = list(csv.DictReader(file))
    bands = (0, 1.5), (1.5, 2), (2, 5), (5, float("inf"))
    split = lambda key: [sum(low < float(r[key]) <= high for r in rows) for low, high in bands]
    return {"windows": [[round(float(r[k]), 2) for k in ("recorded_mean_min", "easy_mean_min", "easy_factor")] for r in rows],
            "off": [{"name": name, "windows": split(key)} for key, name in METHODS]}


def numbers():
    return {"lengths": lengths(), "month": month(), "fixes": fixes(), "guesses": guesses(), "helios": helios()}
