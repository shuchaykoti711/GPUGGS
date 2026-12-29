import json
from pathlib import Path

import pytest
from logs import csv_text, history, slurm

from gpuggs.bridge import SYNTHETIC, Session, default_scenario, dump, undump, view
from gpuggs.modelchoice import EXAMPLE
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
    if raw["induced"]["on"]:
        raw["options"] = [raw["options"][i] for i in (0, 1, 4)]      # solving takes many simulations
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



def test_a_partition_without_a_name_can_be_chosen():
    jobs, starts = history()
    other = slurm(jobs[:50], starts[:50], "cpu").split("\n", 1)[1]
    s = Session()
    s.read_log(slurm(jobs, starts, "") + other)
    assert json.loads(s.set_scenario(imported(workload={"kind": "import", "partition": ""})))["error"] is None
    finish(s, 2)
    assert json.loads(s.view())["quality"]["rows_kept"] == len(jobs)
    assert "partition" in json.loads(s.set_scenario(imported(workload={"kind": "import", "partition": 5})))["error"]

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


@pytest.mark.parametrize("induced", [{"on": False, "elasticity": .5}, {"on": True, "elasticity": .5}])
def test_shared_tasks_give_the_same_view_as_one_session(induced):
    alone, main, helper = Session(), Session(), Session()
    for s in (alone, main, helper):
        s.set_scenario(tiny(induced=induced))
    finish(alone, 2, 1)
    kinds = []
    while tasks := json.loads(main.tasks(2, 1)):
        helper.merge(main.responses())
        kinds.append(tasks[0][0])
        for i, task in enumerate(tasks):
            s = (main, helper)[i % 2]
            s.begin_task(*task, 1)
            while s.step():
                pass
            if s is helper:
                main.merge(helper.share(*task))
    assert kinds == (["solve", "replicate"] if induced["on"] else ["replicate"])
    a, b = json.loads(alone.view()), json.loads(main.view())
    a.pop("simulations"), b.pop("simulations")
    assert a == b


def test_induced_demand_shows_nothing_until_it_is_solved():
    s = Session()
    raw = json.loads(tiny(induced={"on": True, "elasticity": .5}))
    s.set_scenario(json.dumps(raw | {"induced": {"on": False, "elasticity": .5}}))
    finish(s, 2)
    s.set_scenario(json.dumps(raw))
    assert json.loads(s.view())["replicates"] == 0
    finish(s, 2)
    v = json.loads(s.view())
    assert v["replicates"] == 2 and any(r["response"] > 1 for r in v["scenarios"][1]["options"])


@pytest.mark.parametrize("old,new,words", [("[1, 0.7]", "[Infinity, 0.7]", "workload"), ('"gpus": 8', '"gpus": NaN', "pool.gpus"),
                                           ('"seed"', '"note": 1e400, "seed"', "finite")])
def test_numbers_that_are_not_finite_are_refused(old, new, words):
    raw = json.dumps(DEFAULT).replace(old, new)
    assert words in json.loads(Session().set_scenario(raw))["error"]


def test_results_are_settled_only_when_nothing_is_still_to_come():
    s = Session()
    raw = json.loads(tiny()) | {"demand": [{"name": "x3", "multiplier": 3}]}
    s.set_scenario(json.dumps(raw))                       # only renting can carry this, and it is not simulated yet
    assert not json.loads(s.view())["settled"]
    finish(s, 1)
    assert json.loads(s.view())["settled"]
    s.set_scenario(json.dumps(raw | {"options": raw["options"][:2]}))
    assert json.loads(s.view())["settled"]                # nothing to simulate at all


@pytest.mark.parametrize("induced", [False, True])
def test_saved_simulations_come_back_without_running_again(induced):
    text = tiny(induced={"on": induced, "elasticity": .5})
    first = Session()
    first.set_scenario(text)
    finish(first, 2, 1)
    second = Session()
    second.set_scenario(text)
    second.merge(first.finished())
    assert finish(second, 2, 1) == 0
    a, b = json.loads(first.view()), json.loads(second.view())
    assert b["settled"] and a | {"simulations": 0} == b | {"simulations": 0}


def test_a_forgotten_log_is_not_used_by_the_next_pool():
    s = Session()
    s.read_log(csv_text(*history(days=70)))
    imported = tiny(workload={"kind": "import"})
    assert json.loads(s.set_scenario(imported))["error"] is None
    s.forget_log()
    assert "import a job log first" in json.loads(s.set_scenario(imported))["error"]


def test_the_shipped_model_comparison_is_current():
    shipped = json.loads((SHIPPED / "models.json").read_text())
    assert shipped["inputs"] == json.loads(json.dumps(EXAMPLE))
    assert json.loads(Session().choose(json.dumps(EXAMPLE))) == {"error": None, "result": shipped["result"]}
    for x in shipped["examples"]:
        assert json.loads(Session().choose(json.dumps(x["inputs"]))) == {"error": None, "result": x["result"]}


def test_model_comparison_problems_come_back_as_text():
    assert "Enter 1 to 6 models" in json.loads(Session().choose(json.dumps(EXAMPLE | {"models": []})))["error"]
    got = json.loads(Session().summaries(json.dumps([{"name": "a.json", "text": "x"}])))
    assert got["problems"] == [{"file": "a.json", "message": "This file is not valid JSON."}]


def test_shipped_model_pick_is_current():
    for x in json.loads((SHIPPED / "pick.json").read_text()):
        assert json.loads(Session().pick(json.dumps(x["inputs"]))) == {"error": None, "result": x["result"]}
    assert json.loads(Session().pick("{}"))["error"]
    assert json.loads(Session().results(json.dumps([{"name": "a.csv", "text": "x"}])))["error"]
