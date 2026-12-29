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
    # The other implementation ranks the guessed speedup too, so compare the values, not the answer.
    assert max((r for r in got["options"] if r["carries"]), key=lambda r: r["by_v"][0]["value"])["id"] == best
    assert got["cells"][0]["best"] != "Optimize code 1.2x"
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


def test_the_action_says_what_to_do_and_what_it_assumes():
    same = [{"name": "same", "multiplier": 1}]
    at = lambda one, v=2: Study(small(options=[{"kind": "keep"}, one], demand=same, v=v)).run().price()["action"]
    code = {"kind": "optimize", "speedup": 1.2, "share": 1, "hours": 1, "wage": 1}
    assert at(code)[-1]["do"] == "Change nothing. No listed option is worth its cost."       # nobody measured it
    code |= {"measured": [[1.2, 1]]}
    assert at(code)[-1]["do"].startswith("Speed up the code. The work costs about $") and "guess" not in at(code)[-1]["if"]
    rent = at({"kind": "rent", "max_wait_h": 4}, v=10_000)
    assert rent[-1]["do"].startswith("Rent cloud GPUs for jobs that have waited 4 hours. That costs about $")
    assert rent[-1]["if"] == ("Assumes today's demand, and that a result one hour sooner is worth $10,000. "
                              "That value is a guess you can change.")
    assert at({"kind": "buy", "add_gpus": 1}, v=0)[0]["do"] == "Change nothing. No listed option is worth its cost."


def test_switching_to_backfill_costs_staff_time():
    s = small(pool={"gpus": 8, "policy": "fcfs"}, options=[{"kind": "keep"}, {"kind": "reschedule"}], v_grid=[1, 5],
              demand=[{"name": "same", "multiplier": 1}])
    got = Study(s).run().price()
    assert got["action"][0] == {"do": "Switch to backfill. It needs no new hardware, and about $126 a month of staff time.",
                                "if": "Assumes today's demand. The answer is the same at every value of an hour tried, "
                                      f"${s.v_grid[0]:g} to $5."}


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
               {"kind": "optimize", "speedup": 1.2, "share": .5, "hours": 1, "wage": 1, "measured": [[12, 10]]}]
    got = Study(small(options=options, demand=[{"name": "same", "multiplier": 1}])).run().price()
    rows, cells = got["scenarios"][0]["options"], got["scenarios"][0]["cells"]
    for k, note in enumerate(got["speedup"]):
        if not cells[k]["best"].startswith("Optimize"):
            assert note is None
            continue
        top = max(rows[:3], key=lambda r: r["by_v"][k]["net"])
        assert "Only if 50% of jobs gain what the one you measured did: 1.2x." in note["if"]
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
    assert easy["wait_h"] < keep["wait_h"] and round(easy["cash"], 2) == 125.65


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


# Advanced settings. All are optional, and a scenario without them gives what it always gave.

RENT = [{"kind": "rent", "max_wait_h": 4}]


@pytest.fixture(scope="module")
def ran():
    """One finished run. Prices, cutoffs and values of an hour can be changed on it without simulating."""
    return Study(small()).run()


def test_writing_out_the_advanced_defaults_changes_nothing():
    plain = Study(small()).run()
    spelled = Study(small(pool__cutoff=.95, cloud__max_gpus=None, cloud__speed=1, price_range=None)).run()
    assert plain.outcomes == spelled.outcomes and plain.price() == spelled.price()


def test_a_limited_cloud_takes_less_and_leaves_longer_waits():
    tight, free = (Study(small(options=RENT, cloud__max_gpus=most, demand=[{"name": "+25%", "multiplier": 1.25}])).run().price()
                   ["scenarios"][0]["options"][1] for most in (2, None))
    assert tight["cloud_gpu_hours"] < free["cloud_gpu_hours"] and tight["wait_h"] > free["wait_h"]


def test_a_cloud_too_small_for_the_extra_demand_is_never_recommended():
    # Load 1.4 on 8 GPUs is 11.2 GPUs of work. One cloud GPU leaves 10.2 for the pool, so the queue grows forever.
    s = small(options=RENT, cloud__max_gpus=1, demand=[{"name": "+100%", "multiplier": 2}], v_grid=[1])
    study = Study(s).run()
    d = study.price()["scenarios"][0]
    assert study.hopeless(("rent", 4), 2) and d["options"][1]["load"] == pytest.approx(1.4 - 1 / 8)
    assert d["options"][1]["level"] == "over" and d["cells"][0]["best"] is None
    assert not Study(small(options=RENT, cloud__max_gpus=1, cloud__speed=5)).hopeless(("rent", 4), 2)


def test_faster_cloud_gpus_shorten_the_bill_and_the_turnaround():
    slow, fast = (Study(small(options=RENT, cloud__speed=x)).run() for x in (1, 2))
    a, b = (s.price()["scenarios"][1]["options"][1] for s in (slow, fast))
    assert b["cloud_gpu_hours"] == pytest.approx(a["cloud_gpu_hours"] / 2)       # unlimited cloud, so the same jobs go
    assert b["cash"] == pytest.approx(a["cash"] / 2) and b["wait_h"] == a["wait_h"] and b["turnaround_h"] < a["turnaround_h"]


def test_the_cutoff_decides_what_can_be_recommended_without_simulating(ran):
    strict = ran.update(small(v_grid=[1], pool__cutoff=.6))
    assert strict.outcomes is ran.outcomes and not strict.tasks(3)
    for d in strict.price()["scenarios"]:
        for r in d["options"]:
            assert r["carries"] == (r["load"] < .6)
        best = {r["id"]: r for r in d["options"]}.get(d["cells"][0]["best"])
        assert best is None or best["load"] < .6
    today = strict.price()
    d = today["scenarios"][1]
    assert "the current pool is past your 60% cutoff" in today["answer"][0]
    # A strict cutoff rules options out. It does not make a steady pool unsteady, so net benefit still shows.
    assert not d["overloaded"] and d["level"] == "normal" and d["options"][1]["by_v"][0]["net"] is not None
    assert "95%" not in " ".join(today["answer"]) and today["cutoff"] == .6


@pytest.mark.parametrize("path, bad", [("pool__cutoff", 1), ("pool__cutoff", .3), ("cloud__max_gpus", 0), ("cloud__max_gpus", 2.5),
                                       ("cloud__speed", 0), ("price_range", {"gpu": [40000, 50000]}), ("price_range", {"cloud": [1]}),
                                       ("price_range", {"gpu": [1, "x"]}), ("price_range", [])])
def test_bad_advanced_settings_name_the_field(path, bad):
    with pytest.raises(ScenarioError, match=path.split("__")[-1]):
        scenario(**{path: bad})


# Speedups from measured runs

def tuned(**more):
    return [{"kind": "optimize", "speedup": 1.2, "share": 1, "hours": 80, "wage": 100, **more}]


def test_a_measured_speedup_is_total_time_before_over_after():
    s = scenario(options=tuned(measured=[[10, 5], [2, 4], [6, 4.5]]))
    assert s.options[1].speedup == 1.33                       # 18 / 13.5 = 1.3333, rounded down. Not the mean of ratios, 1.28
    assert s.options[1].label == "Optimize code 1.33x"
    typed = scenario(options=tuned(speedup=1.33))
    a, b = (Study(small(options=x.raw["options"])).run().price()["scenarios"][1]["options"][1]["by_v"] for x in (s, typed))
    assert a == b


def test_one_time_costs_add_to_the_hours():
    base, more = (Study(small(options=tuned(**x))).run().price()["scenarios"][1]["options"][1]["cash"]
                  for x in ({}, {"other_cost": 8000}))
    assert more == pytest.approx(2 * base)                    # 80 h at $100 is $8,000 too


def test_the_note_says_where_a_measured_speedup_comes_from():
    view = Study(small(v_grid=[1], options=tuned(measured=[[12, 10], [6, 4]], other_cost=500))).run().price()
    assert view["speedup"][0]["if"] == ("Only if every job gains what the 2 you measured did: 1.28x in total, 1.20x to 1.50x each. "
                                        "It takes 80 hours of work and $500.")
    assert view["options"][1]["measured"] == {"speedup": 1.28, "runs": 2, "low": 1.2, "high": 1.5}


@pytest.mark.parametrize("runs", [[[5, 5]], [[5, 6], [2, 1]], [[5, 0]], [[5]], [["5", 4]], [], "5 4"])
def test_runs_that_show_no_speedup_or_are_broken_are_refused(runs):
    with pytest.raises(ScenarioError):
        scenario(options=tuned(measured=runs))


def test_a_guessed_speedup_is_listed_and_never_the_answer():
    """The same numbers, measured and not. Only the measured one may lead, be safest or appear in what would change."""
    options = lambda **x: [{"kind": "keep"}, {"kind": "buy", "add_gpus": 1}, *tuned(hours=1, **x)]
    guess, real = (Study(small(options=options(**x))).run().price() for x in ({}, {"measured": [[12, 10]]}))
    name = "Optimize code 1.2x"
    rows = lambda p: [r["by_v"] for d in p["scenarios"] for r in d["options"]]
    assert rows(guess) == rows(real)
    cells = lambda p: [c for d in p["scenarios"] for c in d["cells"]]
    leads = lambda p: {c[x] for c in cells(p) for x in ("best", "lead", "runner_up")}
    assert name in leads(real) and name not in leads(guess)
    assert guess["options"][2]["guess"] == "if you can make jobs 1.2x faster" and "guess" not in real["options"][2]
    for part in ("safest", "action", "answer", "changes", "prices", "break_even", "turns", "speedup"):
        assert "1.2x" not in str(guess[part]) and "Speed up" not in str(guess[part]), part
    k = guess["v_grid"].index(1)
    net = next(d for d in guess["scenarios"] if d["multiplier"] == 1)["options"][2]["by_v"][k]["net"]
    assert guess["faster"][k].startswith(f"If you can make jobs 1.2x faster, that would leave you ${net:,.0f} a month better off")
    assert not any(real["faster"])


# Price ranges and break-even points

def test_low_and_high_prices_replace_the_standard_steps(ran):
    s = small(v_grid=[1], price_range={"gpu": [20000, 70000], "cloud": None})
    rows = ran.update(s).price()["prices"][0]
    assert [(r["case"], r["price"]) for r in rows if r["what"] == "GPU"] == [
        ("Low", "$20,000"), ("Base", "$33,000"), ("High", "$70,000")]
    assert [r["case"] for r in rows if r["what"] == "Cloud"] == [None] * 5


@pytest.mark.parametrize("what, path", [("gpu", "ownership__price"), ("cloud", "cloud__price_per_gpu_hour")])
def test_the_best_option_changes_exactly_at_the_break_even_price(what, path, ran):
    study = ran.update(small(v_grid=[.25, 1, 5]))
    base, checked = study.price(), 0
    for k, rows in enumerate(base["break_even"]):
        for i, row in enumerate(rows):
            for side, out in (("below", -1), ("above", 1)):
                if row[what][side]:
                    at = row[what][side]["at"]
                    at_price = lambda p: study.update(small(v_grid=[.25, 1, 5], **{path: p})).price()["scenarios"][i]["cells"][k]
                    before, after = (at_price(at * (1 + e))["best"] for e in (-1e-6 * out, 1e-6 * out))
                    assert (before, after) == (row["best"], row[what][side]["id"])
                    checked += 1
    assert checked >= 5


def test_no_break_even_means_no_price_changes_the_answer(ran):
    study = ran.update(small(v_grid=[1]))
    for i, row in enumerate(study.price()["break_even"][0]):
        for side, prices in (("below", (0, 5000, 20000)), ("above", (60000, 1e6))):
            if not row["gpu"][side]:
                for p in prices:
                    assert study.update(small(v_grid=[1], ownership__price=p)).price()[
                        "scenarios"][i]["cells"][0]["best"] == row["best"]


def test_demand_turns_match_the_map(ran):
    view = ran.price()
    for k, turns in enumerate(view["turns"]):
        best = [d["cells"][k]["best"] for d in view["scenarios"]]
        assert len(turns) == sum(a != b for a, b in zip(best, best[1:]))


def test_the_three_ways_match_the_table(ran):
    view = ran.price()
    k = view["v_grid"].index(view["v"])
    today = next(d for d in view["scenarios"] if d["multiplier"] == 1)
    rows = {r["id"]: r for r in today["options"]}
    fix, rent, buy = view["ways"][k]
    assert [w["name"] for w in (fix, rent, buy)] == ["Fix the queue", "Rent cloud GPUs", "Buy GPUs"]
    assert fix["option"] is None and "already" in fix["why"]
    for way, kind in ((rent, "rent"), (buy, "buy")):
        able = [r for r in rows.values() if r["kind"] == kind and r["carries"]]
        assert way["gain"] == max(r["by_v"][k]["net"] for r in able) == rows[way["option"]]["by_v"][k]["net"]
        assert (way["cost"], way["wait_h"]) == (rows[way["option"]]["cash"], rows[way["option"]]["wait_h"])


# Committed rental

def test_a_committed_rental_beside_buying_and_renting():
    deal = {"kind": "commit", "gpus": 2, "price_per_gpu_hour": 2, "months": 12}
    s = small(options=[{"kind": "keep"}, {"kind": "buy", "add_gpus": 2}, {"kind": "rent", "max_wait_h": 4}, deal])
    study = Study(s).run()
    view = study.price()
    buy, commit = (next(r for r in view["scenarios"][0]["options"] if r["kind"] == k) for k in ("buy", "commit"))
    assert commit["wait_h"] == buy["wait_h"] and commit["cash"] == 2 * 2 * 730
    words = view["options"][3]["commit"]["words"]
    assert words == ("Committing is worth it if you use these GPUs more than 69.2% of the time. That is $2.00 against $2.89 an hour. "
                     "You owe $35,040 over 12 months, used or not.")
    assert [w["name"] for w in view["ways"][0]] == ["Fix the queue", "Rent cloud GPUs", "Commit to a rental", "Buy GPUs"]
    dear = Study(small(options=[{"kind": "keep"}, deal | {"price_per_gpu_hour": 2.89}])).run().price()
    assert dear["options"][1]["commit"]["words"].startswith("Committing is not worth it at this price.")
    cheap = Study(small(options=[{"kind": "keep"}, deal | {"price_per_gpu_hour": 0}], v_grid=[1])).run().price()
    assert "Commit to renting 2 GPUs for 12 months. That costs about $0 a month, used or not." in str(cheap["action"])


def test_no_committed_rental_leaves_no_trace(ran):
    view = ran.price()
    assert not any("commit" in o for o in view["options"]) and all(len(w) == 3 for w in view["ways"])


@pytest.mark.parametrize("part", [{"gpus": 0}, {"gpus": 1.5}, {"months": 0}, {"price_per_gpu_hour": -1}, {"price_per_gpu_hour": None}])
def test_a_broken_committed_rental_is_refused(part):
    with pytest.raises(ScenarioError):
        scenario(options=[{"kind": "commit", "gpus": 2, "price_per_gpu_hour": 2, "months": 12} | part])
