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

from gpuggs import modelpick
from gpuggs.bridge import SYNTHETIC, Session, dump, undump, view
from gpuggs.engine import simulate
from gpuggs.modelchoice import EXAMPLE, analyze
from gpuggs.scenario import DEFAULT, SOURCES, parse
from gpuggs.study import Study
from gpuggs.synthetic import Workload, generate

WEB = Path(__file__).parents[1]
PARTS = 6
START = 1_767_225_600   # 2026-01-01 00:00 UTC


def part(raw, first):
    study = Study(parse(raw))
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


def everything(raw, pool, stored):
    """Every simulation the app can ask for with these inputs. stored reuses the ones on disk."""
    study = Study(parse(raw))
    rows = stored
    if rows is None:
        parts = pool.map(part, [raw] * PARTS, range(PARTS))
        rows = sorted((row for part_rows in parts for row in part_rows), key=lambda x: (x[1], str(x[0]), x[2]))
    wanted = {*(o.physics for o in study.scenario.options), *study._marginal_physics()}
    rows = [row for row in rows if tuple(row[0]) in wanted]
    study.outcomes = undump(rows)
    return rows, view(study, SYNTHETIC)


def sample_log():
    """A made-up job log to try the import with: the example lab, about five months."""
    jobs = generate(replace(Workload(), days=150), 3)
    rows = (f"{i},{START + j.submit},{START + int(start)},{j.runtime},{j.gpus},{j.user},{j.estimate}"
            for i, (j, start) in enumerate(zip(jobs, simulate(jobs, 8, "easy").starts)))
    return "\n".join(["job_id,submit,start,runtime_s,gpus,user,estimate_s", *rows]) + "\n"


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


def example(patch):
    """The default scenario with the parts an example changes."""
    raw = json.loads(json.dumps(DEFAULT))
    return raw | {k: raw[k] | x if isinstance(x, dict) else x for k, x in patch.items()}


if __name__ == "__main__":
    with ProcessPoolExecutor(PARTS) as pool:
        words = "--words" in sys.argv
        stored = lambda path: json.loads((WEB / "src/generated" / path).read_text()) if words else None
        rows, shown = everything(DEFAULT, pool, stored("outcomes.json"))
        write(WEB / "src/generated/example.json", {"scenario": DEFAULT, "view": shown, "sources": SOURCES})
        write(WEB / "src/generated/outcomes.json", rows)
        write(WEB / "src/generated/models.json", {"inputs": EXAMPLE, "result": analyze(EXAMPLE), "examples": model_examples()})
        write(WEB / "src/generated/pick.json", pick_examples())
        for x in json.loads((WEB / "examples.json").read_text()):
            raw = example(x["scenario"])
            old = stored(f"examples/{x['id']}.json")
            rows, shown = everything(raw, pool, old and old["results"][0])
            write(WEB / f"src/generated/examples/{x['id']}.json", {"scenario": raw, "view": shown, "results": [rows, []]})
    write(WEB / "test/parity.json", parity())
    (WEB / "public/sample-jobs.csv").write_text(sample_log())
