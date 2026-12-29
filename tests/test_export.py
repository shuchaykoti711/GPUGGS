import csv
import io
import json

import pytest
from logs import csv_text, history

from gpuggs import __version__, modelchoice, modelpick
from gpuggs.bridge import Session
from gpuggs.cli import main
from gpuggs.diagnose import report, start
from gpuggs.export import export
from gpuggs.importer import read_log
from gpuggs.scenario import DEFAULT

SMALL = json.loads(json.dumps(DEFAULT)) | {"replicates": 2, "seed": 9}


def table(text):
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["where", "measure", "value"] and {len(r) for r in rows} == {3}
    return {(a, b): c for a, b, c in rows[1:]}


@pytest.fixture(scope="module")
def session():
    s = Session()
    s.set_scenario(json.dumps(SMALL))
    s.begin(2, 1)
    while s.step():
        pass
    return s


def test_plan_results_carry_version_seed_and_settings(session):
    data, rows = json.loads(session.report("json")), table(session.report("csv"))
    view = json.loads(session.view())
    assert (data["version"], data["seed"], data["settings"], data["result"]) == (__version__, 9, SMALL, view)
    assert rows["about", "version"] == __version__ and rows["about", "seed"] == "9"
    assert rows["settings / pool", "gpus"] == str(SMALL["pool"]["gpus"])
    today = next(d for d in view["scenarios"] if d["multiplier"] == 1)
    for option in today["options"]:
        assert float(rows[f"result / scenarios / same / options / {option['id']}", "wait_h"]) == option["wait_h"]


def test_exported_settings_run_again_to_the_same_result(session):
    again = Session()
    again.set_scenario(json.dumps(json.loads(session.report("json"))["settings"]))
    again.begin(2, 1)
    while again.step():
        pass
    assert again.report("csv") == session.report("csv")


def test_a_diagnosis_exports_its_settings():
    jobs, starts = history(days=60, policy="fcfs")
    d, _ = start(read_log(csv_text(jobs, starts)), json.dumps({"gpus": 8, "policy": "fcfs", "slower": 1.5}))
    list(d.steps())
    view = d.view()
    data, rows = json.loads(report(view, "Lab", "json")), table(report(view, "Lab", "csv"))
    assert data["seed"] == 0 and data["settings"]["slower"] == 1.5 and data["settings"]["policy"] == "fcfs"
    assert data["result"]["why"] == view["why"]
    backfill = next(r for r in view["fixes"]["rows"] if r["id"] == "backfill")
    assert float(rows["result / fixes / rows / backfill", "cut"]) == backfill["cut"]


@pytest.mark.parametrize("tool,module", [("pick", modelpick), ("choose", modelchoice)])
def test_model_pages_export_without_a_seed(tool, module):
    ask = lambda form: Session().export(json.dumps({"tool": tool, "inputs": module.EXAMPLE, "form": form}))
    data = json.loads(ask("json"))
    assert data["seed"] is None and data["settings"] == module.EXAMPLE
    assert data["result"] == json.loads(json.dumps(module.analyze(module.EXAMPLE)))
    assert table(ask("csv"))["about", "seed"] == "nothing random"


def test_a_typed_name_cannot_run_as_a_formula():
    rows = table(export("x", {"rows": [{"name": "=1+1", "n": -2}]}, {"name": "@SUM(A1)"}, 1, "csv"))
    assert rows["settings", "name"] == "'@SUM(A1)" and rows["result / rows / =1+1", "name"] == "'=1+1"
    assert rows["result / rows / =1+1", "n"] == "-2"


def test_the_command_line_writes_both(tmp_path, capsys):
    jobs, starts = history(days=60)
    log, out = tmp_path / "jobs.csv", tmp_path / "out.csv"
    log.write_text(csv_text(jobs, starts))
    assert main(["diagnose", str(log), "--gpus", "8", "-o", str(out)]) == 0
    assert table(out.read_text())["about", "tool"] == "Why jobs wait"
    plan, out = tmp_path / "s.json", tmp_path / "out.json"
    plan.write_text(json.dumps(SMALL))
    assert main(["report", str(plan), "-o", str(out)]) == 0
    assert json.loads(out.read_text())["seed"] == 9
