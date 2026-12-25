"""Simulate the example lab with the Python engine and write what the web app ships.

    python web/scripts/precompute.py

Run it after any change to the engine, the study or the default scenario. tests/test_bridge.py
fails if the files are stale.
"""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from gpuggs.bridge import SYNTHETIC, Session, dump, undump, view
from gpuggs.scenario import DEFAULT, parse
from gpuggs.study import Study

WEB = Path(__file__).parents[1]
PARTS = 6


def part(first):
    study = Study(parse(DEFAULT))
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


if __name__ == "__main__":
    study = Study(parse(DEFAULT))
    with ProcessPoolExecutor(PARTS) as pool:
        rows = sorted((row for part_rows in pool.map(part, range(PARTS)) for row in part_rows), key=lambda x: (x[1], str(x[0]), x[2]))
    study.outcomes = undump(rows)
    write(WEB / "src/generated/example.json", {"scenario": DEFAULT, "view": view(study, SYNTHETIC)})
    write(WEB / "src/generated/outcomes.json", rows)
    write(WEB / "test/parity.json", parity())
