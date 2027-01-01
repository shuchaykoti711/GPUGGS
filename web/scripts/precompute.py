"""Simulate the example pools with the Python engine and write what the web app ships.

    python web/scripts/precompute.py            # about 5 minutes
    python web/scripts/precompute.py --words    # seconds: keeps the simulations, redoes prices and text

Run it after any change to the engine, the study, the default scenario or web/examples.json. tests/test_bridge.py
fails if the files are stale.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from random import Random

import how

from gpuggs import modelpick
from gpuggs.bridge import SYNTHETIC, Session, dump, text_hash, undump, view
from gpuggs.diagnose import start
from gpuggs.engine import simulate
from gpuggs.importer import read_log
from gpuggs.modelchoice import EXAMPLE, analyze
from gpuggs.scenario import DEFAULT, SOURCES, parse
from gpuggs.study import Study
from gpuggs.synthetic import Workload, generate

WEB = Path(__file__).parents[1]
PARTS = 6
START = 1_767_225_600   # 2026-01-01 00:00 UTC


def loaded(raw, log=None):
    """The study, and how far its workload can be trusted. log is the text of a job log."""
    if log is None:
        return Study(parse(raw)), SYNTHETIC
    session = Session()
    session.read_log(log)
    if problem := json.loads(session.set_scenario(json.dumps(raw)))["error"]:
        raise SystemExit(problem)
    return session.study, session.checked


def part(raw, first, log=None):
    study, _ = loaded(raw, log)
    for r in range(first, study.scenario.replicates, PARTS):
        for d in study.scenario.demand:
            for physics in dict.fromkeys([*(o.physics for o in study.scenario.options), *study._marginal_physics()]):
                if not study.hopeless(physics, d.multiplier):
                    study.outcome(physics, d.multiplier, r)
    return dump(study)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(path.relative_to(WEB), f"{path.stat().st_size / 1024:.0f} KB")


def parity():
    """Results of a small run in this Python, for the test that repeats it in Pyodide."""
    raw = json.loads(json.dumps(DEFAULT)) | {"replicates": 2, "seed": 7, "induced": {"on": True, "elasticity": .5}}
    raw["demand"] = raw["demand"][1:3]
    raw["options"] = [raw["options"][i] for i in (0, 1, 4, 6)]
    session = Session()
    session.set_scenario(json.dumps(raw))
    session.begin(2, 1)
    while session.step():
        pass
    return {"scenario": raw, "view": json.loads(session.view())}


def everything(raw, pool, stored, log=None):
    """Every simulation the app can ask for with these inputs. stored reuses the ones on disk."""
    study, checked = loaded(raw, log)
    rows = stored
    if rows is None:
        parts = pool.map(part, [raw] * PARTS, range(PARTS), [log] * PARTS)
        rows = sorted((row for part_rows in parts for row in part_rows), key=lambda x: (x[1], str(x[0]), x[2]))
    wanted = {*(o.physics for o in study.scenario.options), *study._marginal_physics()}
    rows = [row for row in rows if tuple(row[0]) in wanted]
    study.outcomes = undump(rows)
    return rows, view(study, checked)


def sample_log():
    """A made-up job log to try the import with: the example lab, about five months."""
    jobs = generate(replace(Workload(), days=150), 3)
    rows = (f"{i},{START + j.submit},{START + int(start)},{j.runtime},{j.gpus},{j.user},{j.estimate}"
            for i, (j, start) in enumerate(zip(jobs, simulate(jobs, 8, "easy").starts)))
    return "\n".join(["job_id,submit,start,runtime_s,gpus,user,estimate_s", *rows]) + "\n"


def example_log(x, gpus, policy):
    """A made-up job log for one example. idle is the share of the longer jobs that never touch their GPUs.

    With light, only one-GPU jobs sit idle, and that share of them uses a GPU a little. Such a log also has peak memory on an
    80 GB GPU, where a third of the light jobs need too much to share.
    """
    padding, idle, rng = tuple(x["padding"]), x.get("idle"), Random(5)
    jobs = generate(Workload(gpus, x["load"], x["days"], x["median_runtime_h"] * 3600, x["sigma"], x["max_runtime_h"] * 3600,
                             tuple(map(tuple, x["gpu_mix"])), x["users"], padding), x["seed"])
    rows = [f"{i},{START + int(j.submit)},{START + int(s)},{j.runtime},{j.gpus},{j.user},{j.estimate}"
            for i, (j, s) in enumerate(zip(jobs, simulate(jobs, gpus, policy).starts))]
    head = "job_id,submit,start,runtime_s,gpus,user,estimate_s"
    if idle is not None:
        head += ",gpu_util,gpu_mem"
        light, busy = x.get("light"), lambda: f"{rng.randint(60, 97)},{rng.randint(40, 95)}"

        def small(j):
            if j.gpus == 1 and j.runtime > 7200 and rng.random() < idle:
                return "0,2"
            return f"{rng.randint(6, 18)},{rng.randint(5, 18)}" if j.gpus == 1 and rng.random() < light else busy()

        used = small if light else lambda j: "0,2" if j.runtime > 7200 and rng.random() < idle else busy()
        use = [used(j) for j in jobs]
        rows = [f"{row},{u}" for row, u in zip(rows, use)]
        if light:
            draw = Random(6)            # its own draws, so the other columns stay as they were
            head += ",gpu_mem_gb"
            peak = lambda average: average * .8 if average < 2.5 else draw.uniform(66, 79) if draw.random() < 1 / 3 or average > 18 \
                else draw.uniform(average * .8, 34)
            rows = [f"{row},{peak(int(u.split(',')[1])):.1f}" for row, u in zip(rows, use)]
    return "\n".join([head, *rows]) + "\n"


def diagnosis(raw, log):
    """Why the jobs of a log waited, and every fix replayed."""
    d, first = start(read_log(log), json.dumps(raw["pool"]))
    if d is None:
        raise SystemExit(first)
    for _ in d.steps():
        pass
    return d.view()


def model_examples():
    """The published models under one tight limit at a time."""
    out = []
    for name, limits in (("energy", {"tasks": 1000, "energy": 200}), ("spending", {"tasks": 1000, "budget": 500})):
        inputs = EXAMPLE | {"limits": dict.fromkeys(EXAMPLE["limits"]) | limits}
        out.append({"id": name, "inputs": inputs, "result": analyze(inputs)})
    return out


def pick_examples():
    """The made-up test at three job sizes."""
    rows = [modelpick.EXAMPLE | {"tasks": n} for n in (3000, 1000, 500)]
    return [{"id": str(x["tasks"]), "inputs": x, "result": modelpick.analyze(x)} for x in rows]


def pick_cases():
    """Real questions with made-up numbers. web/pick-examples.json has them."""
    out = []
    for x in json.loads((WEB / "pick-examples.json").read_text()):
        raw = modelpick.EXAMPLE | x["inputs"]
        out.append(x | {"inputs": raw, "result": modelpick.analyze(raw)})
    return out


def example(patch):
    """The default scenario with the parts an example changes."""
    raw = json.loads(json.dumps(DEFAULT))
    whole = lambda x: not isinstance(x, dict) or x.get("kind") == "import"
    return raw | {k: x if whole(x) else raw[k] | x for k, x in patch.items()}


if __name__ == "__main__":
    with ProcessPoolExecutor(PARTS) as pool:
        words = "--words" in sys.argv
        def stored(path):       # a new example has nothing stored yet, so it is simulated
            file = WEB / "src/generated" / path
            return json.loads(file.read_text()) if words and file.exists() else None

        rows, shown = everything(DEFAULT, pool, stored("outcomes.json"))
        write(WEB / "src/generated/example.json", {"scenario": DEFAULT, "view": shown, "sources": SOURCES})
        write(WEB / "src/generated/outcomes.json", rows)
        write(WEB / "src/generated/models.json", {"inputs": EXAMPLE, "result": analyze(EXAMPLE), "examples": model_examples()})
        write(WEB / "src/generated/pick.json", pick_examples())
        write(WEB / "src/generated/pick-cases.json", pick_cases())
        for x in json.loads((WEB / "examples.json").read_text()):
            raw = example(x["scenario"])
            old = stored(f"examples/{x['id']}.json")
            log = example_log(x["log"], raw["pool"]["gpus"], raw["pool"]["policy"]) if "log" in x else None
            rows, shown = everything(raw, pool, old and old["results"][0], log)
            data = {"scenario": raw, "view": shown, "results": [rows, []]}
            if log:
                (WEB / f"src/generated/examples/{x['id']}.csv").write_text(log)
                data["diagnosis"], data["hash"] = diagnosis(raw, log), text_hash(log)
            write(WEB / f"src/generated/examples/{x['id']}.json", data)
    write(WEB / "src/generated/how.json", how.numbers())
    write(WEB / "test/parity.json", parity())
    (WEB / "public/sample-jobs.csv").write_text(sample_log())
