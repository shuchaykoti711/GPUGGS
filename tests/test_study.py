import copy
import csv
from pathlib import Path

import pytest

from gpuggs import Job, Workload, generate, simulate
from gpuggs.demand import WEEK
from gpuggs.scenario import DEFAULT, SOURCES, ScenarioError, parse
from gpuggs.study import Log, Study, user_queue_hours, what_would_change

REFERENCE = Path(__file__).parents[1] / "reference"


def scenario(**changes):
    raw = copy.deepcopy(DEFAULT)
    for path, value in changes.items():
        *parents, last = path.split("__")
        node = raw
        for key in parents:
            node = node[key]
        node[last] = value
    return parse(raw)


def small(**changes):
    return scenario(**{"replicates": 3, **changes})


@pytest.mark.parametrize("name,multiplier,best", [
    ("-20%", .8, "Optimize code 1.2x"), ("+0%", 1, "Optimize code 1.2x"), ("+25%", 1.25, "Rent after 4 h")])
def test_agrees_with_the_separate_implementation(name, multiplier, best):
    """Same lab as reference/demand_map.py, different random streams."""
    s = scenario(pool__policy="easy_oracle", demand=[{"name": name, "multiplier": multiplier}], v_grid=[1],
                 ownership__price=24400, cloud__price_per_gpu_hour=2.73)      # the prices the reference used
    assert s.gpu_month == pytest.approx(882.27, abs=.005)
    rows = {r["option"]: r for r in csv.DictReader((REFERENCE / "demand_map.csv").open()) if r["demand"] == name}
    got = Study(s).run().price()["scenarios"][0]
    assert got["cells"][0]["best"] == best
    names = {"Keep current pool": "keep", "Buy 1 GPU": "buy 1", "Buy 2 GPUs": "buy 2", "Buy 4 GPUs": "buy 4",
             "Rent after 4 h": "rent after 4 h",
             "Rent after 24 h": "rent after 24 h", "Optimize code 1.2x": "tune code 1.2x"}
    assert len(got["options"]) == 7
    for r in got["options"]:
        ref = rows[names[r["id"]]]
        assert r["wait_h"] == pytest.approx(float(ref["mean_wait_h"]), rel=.2, abs=.05), r["id"]
        assert r["cash"] == pytest.approx(float(ref["cash_per_month"]), rel=.1), r["id"]


def test_pricing_never_simulates():
    study = Study(small()).run()
    before = study.simulations
    study.price()
    again = study.update(small(v=3.3, cloud__price_per_gpu_hour=9, ownership__price=1, options=[
        {"kind": "buy", "add_gpus": 1}, {"kind": "optimize", "speedup": 1.2, "share": 1, "hours": 1, "wage": 1}]))
    again.run()
    assert again.simulations == 0 and study.simulations == before
    assert 3.3 in again.price()["v_grid"]


@pytest.mark.parametrize("what, path, factor", [
    ("GPU", "ownership__price", .5), ("GPU", "ownership__price", 2),
    ("Cloud", "cloud__price_per_gpu_hour", .75), ("Cloud", "cloud__price_per_gpu_hour", 2)])
def test_the_price_table_matches_a_run_with_that_price(what, path, factor):
    study = Study(small(v_grid=[1, 5])).run()
    part, key = path.split("__")
    moved = study.update(small(v_grid=[1, 5], **{path: DEFAULT[part][key] * factor})).price()
    for k, rows in enumerate(study.price()["prices"]):
        row = [x for x in rows if x["what"] == what][[.5, .75, 1, 1.25, 2].index(factor)]
        assert row["best"] == [d["cells"][k]["best"] for d in moved["scenarios"]]
        assert [x["best"] for x in rows if x["now"]] == [[d["cells"][k]["best"] for d in study.price()["scenarios"]]] * 2


def test_default_prices_say_what_they_are():
    gpu, cloud = SOURCES["gpu"], SOURCES["cloud"]
    assert gpu["text"].startswith("Rough estimate, not a quote.") and "card only" in gpu["text"]
    assert f"${DEFAULT['ownership']['price']:,}" in gpu["text"] and f"${DEFAULT['cloud']['price_per_gpu_hour']}" in cloud["text"]
    for x in gpu["listings"] + cloud["listings"]:
        assert "80GB" in x["item"] and x["status"] and x["seen"] == DEFAULT["prices_as_of"] and x["url"].startswith("https://")


@pytest.mark.parametrize("change", [dict(pool__gpus=9), dict(workload__load=.6), dict(seed=2), dict(cloud__provision_min=11),
                                    dict(pool__policy="fcfs")])
def test_changes_that_matter_simulate_again(change):
    study = Study(small()).run(1)
    assert not study.update(small(**change)).outcomes


def test_more_replicates_extend_the_same_results():
    a, b = Study(small()), Study(small())
    a.run(1).run(3)
    b.run(3)
    assert a.outcomes == b.outcomes and a.price() == b.price()
    assert a.price()["replicates"] == 3


def test_overloaded_pool_hides_net_benefit_and_ranks_by_total_cost():
    p = Study(small()).run().price()
    top = next(s for s in p["scenarios"] if s["name"] == "+100%")
    assert top["overloaded"]
    assert all(b["net"] is None and b["nets"] is None for r in top["options"] for b in r["by_v"])
    able = {r["id"]: r["by_v"][2]["total_cost"] for r in top["options"] if r["carries"] and r["by_v"]}
    assert top["cells"][2]["best"] == min(able, key=able.get)
    keep = top["options"][0]
    assert not keep["carries"] and keep["wait_h"] is None and keep["load"] == pytest.approx(1.4)


def test_the_answer_names_the_right_level():
    for load, words in ((.97, "At today's demand, the current pool has very long waits and little headroom. "),
                        (1.1, "Today's demand exceeds capacity, so the queue keeps growing. ")):
        got = Study(small(workload__load=load, demand=[{"name": "same", "multiplier": 1}])).run().price()
        assert got["answer"][0].startswith(words) and got["answer"][0][len(words)].isupper()
        assert ("keeps growing" in " ".join(got["answer"])) == (load > 1)


def test_no_option_can_carry():
    s = small(options=[{"kind": "keep"}, {"kind": "buy", "add_gpus": 1}], demand=[{"name": "huge", "multiplier": 3}])
    p = Study(s).run().price()
    assert p["scenarios"][0]["cells"][0]["best"] is None and p["safest"][0]["id"] is None
    assert "No listed option" in p["answer"][0]


def test_safest_option_carries_every_scenario_and_has_the_smallest_regret():
    p = Study(small()).run().price()
    for safe in p["safest"]:
        assert safe["regrets"][safe["id"]] == min(safe["regrets"].values()) >= 0
        for s in p["scenarios"]:
            assert next(r for r in s["options"] if r["id"] == safe["id"])["carries"]


def test_the_best_option_without_a_speedup():
    options = [{"kind": "keep"}, {"kind": "buy", "add_gpus": 1}, {"kind": "rent", "max_wait_h": 4},
               {"kind": "optimize", "speedup": 1.2, "share": .5, "hours": 1, "wage": 1}]
    got = Study(small(options=options, demand=[{"name": "same", "multiplier": 1}])).run().price()
    rows, cells = got["scenarios"][0]["options"], got["scenarios"][0]["cells"]
    for k, note in enumerate(got["speedup"]):
        if not cells[k]["best"].startswith("Optimize"):
            assert note is None
            continue
        top = max(rows[:3], key=lambda r: r["by_v"][k]["net"])
        assert "makes 50% of jobs 1.2x faster" in note["if"]
        assert ("keeping" if top["kind"] == "keep" else top["id"].split(" ", 1)[1].split(" h")[0]) in note["without"]
    assert any(got["speedup"])


def test_marginal_gpus_add_up_to_buying_them_together():
    study = Study(small()).run(marginal=1)
    p = study.price()
    steps = [m["net_by_v"][2] for m in study.marginal(1)]
    today = next(s for s in p["scenarios"] if s["name"] == "same")
    buy = {r["id"]: r["by_v"][2]["net"] for r in today["options"]}
    assert len(steps) == 8
    assert sum(steps[:1]) == pytest.approx(buy["Buy 1 GPU"])
    assert sum(steps[:4]) == pytest.approx(buy["Buy 4 GPUs"])


def test_marginal_starts_after_the_first_pool_that_carries_the_demand():
    study = Study(small()).run(marginal=1.5)
    first = study.marginal(1.5)
    assert first[0]["carries"] and first[0]["net_by_v"] is None and first[1]["net_by_v"] is not None


def test_demand_uses_the_same_jobs_and_optimization_reaches_the_same_ones():
    study = Study(small())
    low, high = (set(study._jobs(("keep",), m, 0)) for m in (1, 1.25))
    assert low < high and list(study._jobs(("keep",), 1, 0)) == generate(
        Workload(gpus=8, load=.7, days=14 * 730 / 24, median_runtime=1.187 * 3600), 1000)
    faster = ("optimize", 2, .5)
    low, high = (set(study._jobs(faster, m, 0)) for m in (1, 1.25))
    assert low < high


def test_overload_guess_matches_simulated_load():
    study = Study(scenario(replicates=30, options=[{"kind": "buy", "add_gpus": 2}, {"kind": "optimize", "speedup": 2, "share": .5,
                           "hours": 0, "wage": 0}], demand=[{"name": "same", "multiplier": 1}])).run()
    for r, o in zip(study.price()["scenarios"][0]["options"], study.scenario.options):
        assert r["load"] == pytest.approx(study.expected_load(o.physics, 1), rel=.06)


def test_induced_demand():
    one = dict(options=[{"kind": "buy", "add_gpus": 1}], demand=[{"name": "same", "multiplier": 1}], v_grid=[1],
               replicates=10, pool__policy="easy_oracle")
    row = lambda e: Study(scenario(**one, induced={"on": e > 0, "elasticity": e})).run().price()["scenarios"][0]["options"]
    keep, plain = row(0)
    _, half = row(.5)
    _, strong = row(2)
    assert plain["response"] == 1 < half["response"] < strong["response"] < 1.3
    assert half["response"] == pytest.approx(1.10, abs=.05)     # reference/induced_demand.csv
    assert plain["by_v"][0]["net"] > half["by_v"][0]["net"] > strong["by_v"][0]["net"]
    for r in (half, strong):
        assert plain["turnaround_h"] < r["turnaround_h"] <= keep["turnaround_h"]
        assert not r["response_capped"]


def test_user_queue_hours_count_each_hour_once_per_user():
    assert user_queue_hours([("a", 0, 10), ("a", 2, 5), ("a", 8, 12), ("a", 20, 21), ("b", 0, 3)]) == 12 + 1 + 3


def test_reschedule_helps_an_fcfs_pool():
    s = small(pool__policy="fcfs", options=[{"kind": "reschedule"}], demand=[{"name": "same", "multiplier": 1}])
    keep, easy = Study(s).run().price()["scenarios"][0]["options"]
    assert easy["wait_h"] < keep["wait_h"] and easy["cash"] == 0


def test_imported_log_resamples_weeks_and_scales_them():
    jobs = tuple(j for j in generate(Workload(days=35), 4))
    s = small(workload={"kind": "import"})
    with pytest.raises(ValueError, match="imported log"):
        Study(s)
    study = Study(s, Log(jobs, 0, 5)).run()
    p = study.price()
    assert p["replicates"] == 3 and p["scenarios"][1]["options"][0]["wait_h"] > 0
    runtimes = {j.runtime for j in jobs if j.submit < 5 * WEEK}
    assert {j.runtime for j in study._jobs(("keep",), 2, 0)} <= runtimes


def test_what_would_change_names_the_crossing():
    s = small()
    p = Study(s).run().price()
    lines = what_would_change(s, p["scenarios"], 2)
    assert len(lines) == 5 and "today's demand" in lines[1] and "per job-hour" in lines[1]


def test_totals_by_hand():
    begin = 2 * 730 * 3600
    result = simulate([Job(begin - 1, 7200, 1, user="a"), Job(begin, 3600, 1, user="a"), Job(begin, 3600, 1, user="b")], 1)
    o = Study._total(result)
    assert (o.jobs * 12, o.runtime * 12, o.cloud_jobs) == (2, 2, 0)
    assert o.wait * 12 == pytest.approx((7199 + 10799) / 3600) == pytest.approx(o.user_wait * 12)


@pytest.mark.parametrize("changes,words", [
    (dict(pool__gpus=0), "pool.gpus must be between"), (dict(pool__gpus="8"), "pool.gpus must be a number"),
    (dict(pool__policy="magic"), "pool.policy must be one of"), (dict(schema_version=9), "schema_version 9"),
    (dict(workload__load=float("nan")), "workload.load"), (dict(options=[]), "options must be a list"),
    (dict(options=[{"kind": "buy"}]), "options[0].add_gpus is missing"), (dict(options=[{"kind": "reschedule"}]), "fcfs"),
    (dict(options=[{"kind": "buy", "add_gpus": 1}] * 2), "differ"),
    (dict(demand=[{"name": "a", "multiplier": 99}]), "demand[0].multiplier"),
    (dict(ownership__years=2.5), "whole number"), (dict(workload__gpu_mix=[[16, 1]]), "fit the pool"),
    (dict(options=[{"kind": "optimize", "speedup": 1, "share": 1, "hours": 0, "wage": 0}]), "speedup above 1"),
    (dict(workload__gpu_mix=[["x", 1]]), "workload")])
def test_bad_scenarios_name_the_field(changes, words):
    with pytest.raises(ScenarioError) as error:
        scenario(**changes)
    assert words in str(error.value)


def test_missing_sections_are_reported():
    with pytest.raises(ScenarioError, match="pool is missing"):
        parse({k: v for k, v in DEFAULT.items() if k != "pool"})
    with pytest.raises(ScenarioError, match="must be an object"):
        parse([])


def test_input_hash_follows_the_inputs():
    assert small().input_hash == small().input_hash != small(v=2).input_hash
