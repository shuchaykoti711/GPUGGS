import json
from pathlib import Path

from logs import csv_text, history, slurm

from gpuggs.bridge import SYNTHETIC, Session, default_scenario, dump, undump, view
from gpuggs.scenario import DEFAULT, parse
from gpuggs.study import Study

SHIPPED = Path(__file__).parents[1] / "web" / "src" / "generated"


def finish(session, n, marginal=None):
    session.begin(n, marginal)
    count = 0
    while session.step():
        count += 1
    return count


def tiny(**changes):
    raw = json.loads(default_scenario()) | {"replicates": 2} | changes
    raw["demand"] = raw["demand"][:2]
    return json.dumps(raw)


def test_a_session_simulates_then_reprices_for_free():
    s = Session()
    assert json.loads(s.set_scenario(tiny())) == {"error": None, "replicates": 2}
    assert json.loads(s.view())["replicates"] == 0
    assert finish(s, 1) == 14 and finish(s, 2, 1) == 14 + 10   # 5 pools not already covered, 2 replicates each
    s.set_scenario(tiny(v=7.7))
    assert finish(s, 2, 1) == 0
    v = json.loads(s.view())
    assert 7.7 in v["v_grid"] and v["replicates"] == 2 and len(v["marginal"]["same"]) == 8


def test_partial_runs_compare_options_on_the_same_replicates():
    s = Session()
    s.set_scenario(tiny())
    finish(s, 1)
    s.begin(2)
    s.step()
    v = json.loads(s.view())
    assert v["replicates"] == 1 and {len(r["by_v"][0]["nets"]) for r in v["scenarios"][0]["options"]} == {1}


def test_returning_to_the_shipped_example_does_not_simulate():
    s = Session()
    s.set_scenario(default_scenario())
    s.restore((SHIPPED / "outcomes.json").read_text())
    s.set_scenario(tiny())
    s.set_scenario(json.dumps(DEFAULT | {"seed": 5}))
    assert json.loads(s.view())["replicates"] == 0
    s.set_scenario(default_scenario())
    assert finish(s, 60, 1) == 0


def test_errors_come_back_as_text():
    s = Session()
    assert "pool.gpus" in json.loads(s.set_scenario(tiny(pool={"gpus": 0, "policy": "easy"})))["error"]
    assert "job log" in json.loads(s.set_scenario(tiny(workload={"kind": "import"})))["error"]
    assert json.loads(s.set_scenario("{nope"))["error"]


def test_dump_round_trips():
    study = Study(parse(json.loads(tiny()))).run(1)
    assert undump(json.loads(json.dumps(dump(study)))).keys() == study.outcomes.keys()


def test_shipped_example_matches_this_engine():
    """If this fails, run python web/scripts/precompute.py"""
    shipped = json.loads((SHIPPED / "example.json").read_text())
    assert shipped["scenario"] == DEFAULT
    rows = undump(json.loads((SHIPPED / "outcomes.json").read_text()))
    study = Study(parse(DEFAULT))
    study.outcomes = rows
    assert json.loads(json.dumps(view(study, SYNTHETIC))) == shipped["view"]
    fresh = Study(parse(DEFAULT)).run(1)
    for key, outcome in undump(json.loads(json.dumps(dump(fresh)))).items():
        assert rows[key] == outcome


def imported(**changes):
    return tiny(**{"workload": {"kind": "import"}, **changes})


def test_import_choose_and_grade():
    jobs, starts = history()
    other = slurm(jobs[:50], starts[:50], "cpu").split("\n", 1)[1]
    s = Session()
    info = json.loads(s.read_log(slurm(jobs, starts) + other))
    assert info["error"] is None and [p["name"] for p in info["partitions"]] == ["gpu", "cpu"]
    assert info["partitions"][0]["peak_gpus"] == 8
    assert "partition" in json.loads(s.set_scenario(imported()))["error"]
    scenario = imported(workload={"kind": "import", "partition": "gpu"})
    assert json.loads(s.set_scenario(scenario))["error"] is None
    finish(s, 2)
    v = json.loads(s.view())
    assert v["reliability"]["grade"] == "supported" and v["advice"] == "full" and v["quality"]["rows_kept"] == len(jobs)
    assert any("lean high" in x for x in v["limits"])
    s.set_scenario(json.dumps(json.loads(scenario) | {"v": 9}))
    assert finish(s, 2) == 0


def test_short_or_unchecked_logs_give_no_dollar_advice():
    s = Session()
    s.read_log(csv_text(*history(days=20)))
    s.set_scenario(imported())
    assert json.loads(s.view())["advice"] == "none"
    s.read_log(csv_text(*history(), columns=("submit", "runtime_s", "gpus")))
    s.set_scenario(imported())
    v = json.loads(s.view())
    assert v["advice"] == "none" and v["reliability"]["grade"] == "not_supported"


def test_a_log_under_a_week_is_refused():
    s = Session()
    s.read_log(csv_text(*history(days=4)))
    assert "less than one full week" in json.loads(s.set_scenario(imported()))["error"]


def test_a_bad_log_keeps_the_previous_one():
    s = Session()
    s.read_log(csv_text(*history(days=30)))
    assert "header" in json.loads(s.read_log("a,b\n1,2\n"))["error"]
    assert json.loads(s.set_scenario(imported()))["error"] is None
