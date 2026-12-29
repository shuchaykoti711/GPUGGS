import copy
import random
from fractions import Fraction
from itertools import combinations, product

import pytest

from gpuggs import modelchoice
from gpuggs.modelchoice import EXAMPLE, ChoiceError, Knob, analyze, exact, knobs, parse, solve, switch, whole_tasks, wilson

GLM, QWEN, GEMMA, B120, B20 = range(5)


def example(**changes):
    raw = copy.deepcopy(EXAMPLE)
    raw["limits"].update(changes.pop("limits", {}))
    return raw | changes


def typed(*rows, **changes):
    usual = {"machine": "8x H100", "success": .5, "cost": 1, "energy_kj": 100, "seconds": 60}
    models = [{"name": f"M{i}"} | usual | row for i, row in enumerate(rows)]
    return example(models=models, **changes)


# Check values from docs/bigger-model.md

def test_net_value_of_each_published_model():
    models = analyze(EXAMPLE)["models"]
    assert [m["per"]["task"] for m in models] == pytest.approx([72.27, 63.69, 40.52, 37.75, 34.76])
    assert [m["per"]["mj"] for m in models] == pytest.approx([168.1, 123.4, 417.5, 275.7, 336.0], rel=.01)
    assert [m["never"] for m in models] == [False, True, False, True, True]


@pytest.mark.parametrize("energy, glm, gemma, worth", [(50, 0, 515.5, 20887), (97, 0, 1000, 40520), (200, 309.3, 690.7, 50341),
                                                       (430, 1000, 0, 72270), (900, 1000, 0, 72270)])
def test_best_mix_at_each_energy_limit(energy, glm, gemma, worth):
    got = analyze(example(limits={"energy": energy}))
    assert [round(m["tasks"], 1) for m in got["models"]] == [glm, 0, gemma, 0, 0]
    assert got["total"] == pytest.approx(worth, abs=.5)


def test_whole_tasks_at_200_mj():
    got = analyze(example(limits={"energy": 200}))
    assert got["whole"]["counts"] == [309, 0, 691, 0, 0]
    assert got["whole"]["worth"] == pytest.approx(50330.75)
    energy = next(row for row in got["limits"] if row["limit"] == "energy")
    assert energy["whole_used"] == pytest.approx(199.897)


@pytest.mark.parametrize("energy, worth", [(200, 95.35), (50, 417.7), (430, 0), (500, 0)])
def test_a_little_more_energy(energy, worth):
    row = analyze(example(limits={"energy": energy}))["limits"][1]
    assert row["worth"] == pytest.approx(worth, abs=.05)


def test_actual_gain_from_one_more_mj():
    row = analyze(example(limits={"energy": 200}, **{"raise": {"tasks": 10, "energy": 1, "budget": 10, "hours": 1}}))["limits"][1]
    assert row["gain"] == pytest.approx(95.25)


def test_answer_line():
    assert analyze(EXAMPLE)["answer"] == ["You run out of tasks before energy, so use GLM 5.2 on 8x H200.",
                                          "Below 119 kWh (430 MJ) a day, start moving tasks to Gemma 4 31B on 8x H100."]


def test_gemma_would_need_1_78_times_the_value():
    c = parse(EXAMPLE)
    at, then = switch(c, next(k for k in knobs(c) if k.key == f"boost:{GEMMA}"), True)
    assert float(at) == pytest.approx(1.7836, abs=1e-4)
    assert then == {GEMMA}


def test_electricity_would_need_to_cost_343_a_kwh_more():
    c = parse(example(own_machine=True, limits={"energy": None}))
    at, then = switch(c, next(k for k in knobs(c) if k.key == "all:electricity"), True)
    assert float(at) == pytest.approx(343.2, abs=.1)
    assert then == {GEMMA}


# At, just above and just below the points where the mix changes

@pytest.mark.parametrize("energy, spent, glm, gemma, start", [
    (430.001, ["tasks"], 1000, 0, "You run out of tasks before energy, so use GLM 5.2"),
    (430, ["tasks", "energy"], 1000, 0, "You run out of tasks and energy, so use GLM 5.2"),
    (429.999, ["tasks", "energy"], 999, 1, "You run out of tasks and energy, so split the work: 999 tasks to GLM 5.2"),
    (97.333, ["tasks", "energy"], 1, 999, "You run out of tasks and energy, so split the work: 999 tasks to Gemma"),
    (97.332, ["tasks", "energy"], 0, 1000, "You run out of tasks and energy, so use Gemma"),
    (97, ["tasks", "energy"], 0, 1000, "You run out of tasks and energy, so use Gemma"),
    (96.999, ["energy"], 0, 999, "You run out of energy before tasks, so give 999 tasks to Gemma"),
])
def test_both_sides_of_each_switching_point(energy, spent, glm, gemma, start):
    got = analyze(example(limits={"energy": energy}))
    assert got["spent"] == spent == [x["limit"] for x in got["limits"] if x["full"]]
    assert got["whole"]["counts"] == [glm, 0, gemma, 0, 0] and got["whole"]["proved"]
    assert got["answer"][0].startswith(start)


def test_every_limit_that_runs_out_is_named():
    got = analyze(example(limits={"energy": 430, "budget": 1920}))
    assert got["spent"] == ["tasks", "energy", "budget"]
    assert got["answer"][0] == "You run out of tasks, energy and money, so use GLM 5.2 on 8x H200."
    # At exactly 430 MJ, more energy alone is worth nothing and less of it costs something.
    assert next(x for x in got["limits"] if x["limit"] == "energy")["worth"] == 0


def test_a_switching_point_that_is_the_limit_itself_is_mentioned():
    turn = lambda energy: analyze(example(limits={"energy": energy}))["answer"][1]
    assert turn(97) == "Above 26.9 kWh (97 MJ) a day, start moving tasks to GLM 5.2 on 8x H200."
    assert turn(430).startswith("Below 119 kWh (430 MJ) a day, start moving tasks to Gemma")


def test_the_action_comes_first_with_what_it_assumes():
    got = analyze(example(limits={"energy": 200}))
    assert got["action"] == "Split the work: 691 tasks to Gemma 4 31B on 8x H100 and 309 tasks to GLM 5.2 on 8x H200."
    assert got["why"] == "You run out of tasks and energy."
    assert "benchmark tasks" in got["assumes"] and "guess" not in got["assumes"]
    typed = [{"name": "A", "machine": "API", "success": .5, "cost": 1}]
    got = analyze(example(models=typed, limits={"energy": 200}))
    assert got["action"] == "Use A on API." and got["why"] == "You run out of tasks."
    assert got["assumes"] == ("Assumes a success is worth $50.00: 1 hour of expert time at $50 an hour. "
                              "Both are guesses until you enter your own.")
    assert "guess" not in analyze(example(models=typed, wage=80))["assumes"]


def test_an_api_model_needs_only_a_name_a_price_and_a_success_rate():
    got = analyze(example(models=[*EXAMPLE["models"], {"name": "A", "machine": "API", "success": .5, "cost": 1}]))
    assert got["models"][-1]["energy_kj"] is None and got["models"][-1]["per"]["mj"] is None      # unknown, never zero
    assert got["off"]["energy"] == "The energy limit is off. Energy per task is missing for A."
    assert "energy" not in {x["limit"] for x in got["limits"]} and got["map"]["cells"] is None


# Whole tasks

def test_one_dollar_buys_one_gemma_task():
    got = analyze(example(limits={"budget": 1}))
    assert [m["whole"] for m in got["models"]] == [0, 0, 1, 0, 0]
    assert got["whole"]["worth"] == pytest.approx(40.52) and got["whole"]["words"] == "Best possible"
    assert got["answer"][0] == ("You run out of money before tasks and energy, so give 1 task to Gemma 4 31B on 8x H100, "
                                "and leave 999 of 1,000 tasks undone.")
    assert got["models"][GEMMA]["tasks"] == pytest.approx(1 / .86) and got["total"] == pytest.approx(40.52 / .86)
    assert next(x for x in got["limits"] if x["limit"] == "budget")["whole_used"] == pytest.approx(.86)


def test_limits_too_small_for_one_task_recommend_nothing():
    got = analyze(example(limits={"budget": .5}))
    assert got["answer"] == ["Leave the tasks undone. The limits are too small for one task."]
    assert got["whole"]["worth"] == 0 < got["total"]


def test_nothing_is_called_best_without_proof(monkeypatch):
    raw = example(limits={"energy": 200, "budget": 1177.5})
    sure = analyze(raw)
    monkeypatch.setattr(modelchoice, "STEPS", 1)
    monkeypatch.setattr(modelchoice, "whole_tasks", lambda *a: whole_tasks(*a, steps=1))
    got = analyze(raw)
    assert sure["whole"]["proved"] and not got["whole"]["proved"] and got["whole"]["gap"] > 0
    assert got["whole"]["words"].startswith("Not proved best. Within ")
    assert got["whole"]["worth"] <= sure["whole"]["worth"] <= got["whole"]["bound"]
    for rough, true in zip(got["limits"], sure["limits"]):
        assert rough["gain_exact"] or rough["gain_low"] <= true["gain"] <= rough["gain_high"] + 1e-9
        assert rough["gain"] >= 0


@pytest.mark.parametrize("seed", range(3))
def test_whole_and_split_results_agree_with_each_other(seed):
    rng = random.Random(seed)
    for _ in range(25):
        rows = [{"success": rng.randint(30, 95) / 100, "cost": rng.randint(5, 400) / 100, "energy_kj": rng.randint(20, 600)}
                for _ in range(rng.randint(1, 5))]
        got = analyze(typed(*rows, limits={"tasks": rng.choice([3, 40, 1000]), "energy": rng.choice([None, .3, 90]),
                                           "budget": rng.choice([None, 2, 700])}))
        whole = got["whole"]
        assert [m["whole"] for m in got["models"]] == whole["counts"]
        assert whole["worth"] == pytest.approx(sum(m["whole"] * m["per"]["task"] for m in got["models"]))
        assert whole["worth"] <= whole["bound"] + 1e-9 <= got["total"] + 2e-9
        assert all(x["whole_used"] <= x["cap"] + 1e-9 for x in got["limits"])
        for m in got["models"]:
            assert (m["label"] in got["answer"][0]) == bool(m["whole"])


def test_two_small_ones_beat_one_big_one():
    got = whole_tasks([7, 5.5], [[1, 1], [6, 5]], [1000, 10])
    assert (got.counts, got.worth, got.gap) == ([0, 2], 11, 0)


def test_no_tolerance_hides_a_better_mix():
    got = whole_tasks([11, 5.49, 10.5], [[1, 1, 1], [20000001, 10000000, 20000000]], [2, 20000000])
    assert (got.counts, got.worth, got.gap) == ([0, 2, 0], Fraction("10.98"), 0)


def small_problem(rng):
    n, m = rng.randint(1, 5), rng.randint(1, 4)
    net = [rng.choice([rng.randint(-20, 200), round(rng.uniform(1, 100), 2)]) for _ in range(n)]
    use = [[1] * n] + [[rng.choice([0, rng.randint(1, 30), round(rng.uniform(.1, 20), 2)]) for _ in range(n)] for _ in range(m - 1)]
    return net, use, [rng.randint(0, 7)] + [rng.randint(0, 60) for _ in range(m - 1)]


def every_corner(net, use, cap):
    """The best split mix by the textbook method: n of all n + m lines meet at each corner."""
    n = len(net)
    lines = [([exact(a) for a in row], exact(c)) for row, c in zip(use, cap)]
    lines += [([Fraction(-int(i == j)) for i in range(n)], Fraction(0)) for j in range(n)]
    best = None
    for some in combinations(lines, n):
        a = [[*row, c] for row, c in some]
        for col in range(n):
            p = next((i for i in range(col, n) if a[i][col]), None)
            if p is None:
                break
            a[col], a[p] = a[p], a[col]
            a[col] = [v / a[col][col] for v in a[col]]
            a = [row if i == col else [v - row[col] * w for v, w in zip(row, a[col])] for i, row in enumerate(a)]
        else:
            x = [row[-1] for row in a]
            if all(sum(v * w for v, w in zip(row, x)) <= c for row, c in lines):
                worth = sum(exact(v) * w for v, w in zip(net, x))
                best = worth if best is None else max(best, worth)
    return best


@pytest.mark.parametrize("seed", range(8))
def test_solver_matches_every_possibility(seed):
    rng = random.Random(seed)
    for _ in range(60):
        net, use, cap = small_problem(rng)
        total, x = solve(net, use, cap)
        assert total == every_corner(net, use, cap)
        assert min(x) >= 0 and all(sum(exact(a) * b for a, b in zip(row, x)) <= c for row, c in zip(use, cap))
        fits = [k for k in product(range(cap[0] + 1), repeat=len(net))
                if all(sum(exact(a) * b for a, b in zip(row, k)) <= c for row, c in zip(use, cap))]
        best = max(sum(exact(a) * b for a, b in zip(net, k)) for k in fits)
        got = whole_tasks(net, use, cap, steps=10_000)
        assert tuple(got.counts) in fits
        assert (got.worth, got.gap) == (best, 0)
        early = whole_tasks(net, use, cap, steps=3)
        assert tuple(early.counts) in fits and early.worth <= best <= early.bound


@pytest.mark.parametrize("seed", range(4))
def test_the_quick_path_gives_what_checking_every_corner_gives(seed, monkeypatch):
    rng, problems = random.Random(100 + seed), []
    for _ in range(150):
        rows = [{"success": rng.randint(3, 9) / 10, "cost": rng.randint(0, 5), "energy_kj": rng.randint(0, 200),
                 "seconds": rng.randint(0, 900)} for _ in range(rng.randint(1, 6))]
        problems.append(parse(typed(*rows, limits={"tasks": rng.choice([1, 7, 1000]), "energy": rng.choice([None, 0, 50]),
                                                   "budget": rng.choice([None, 1, 900]), "hours": rng.choice([None, 0, 60])})))
    answers = lambda: [(solve(*c.problem()), modelchoice._best_corner(c)) for c in problems]
    quick, simplex = answers(), modelchoice._simplex
    monkeypatch.setattr(modelchoice, "_simplex", lambda *a: (*simplex(*a)[:3], False, False))      # never trust it
    assert quick == answers()


def test_stopping_early_reports_the_gap():
    rng = random.Random(1)
    for _ in range(500):
        got = whole_tasks(*small_problem(rng), steps=1)
        if got.gap:
            assert got.bound > got.worth
            return
    raise AssertionError("no problem needed a second step")


# Switching points

@pytest.mark.parametrize("seed", range(6))
def test_nothing_switches_before_the_switching_point(seed):
    rng = random.Random(seed)
    for _ in range(5):
        rows = [{"success": rng.randint(30, 95) / 100, "cost": rng.randint(5, 400) / 100, "energy_kj": rng.randint(20, 600),
                 "seconds": rng.randint(20, 900)} for _ in range(rng.randint(2, 4))]
        c = parse(typed(*rows, missed=rng.choice([0, 20]), limits={"tasks": 1000, "energy": rng.randint(20, 500),
                                                                "budget": rng.choice([None, 900]), "hours": rng.choice([None, 60])}))
        for knob in knobs(c):
            for up in (False, True):
                got, answer = switch(c, knob, up), c.used()
                far = got[0] if got else (knob.most or max(knob.now * 20, Fraction(20))) if up else Fraction(0)
                for i in range(1, 12):
                    t = knob.now + (far - knob.now) * Fraction(i, 12)
                    assert knob.at(c, t).used() == answer, (knob, up, float(t))
                if got:
                    past = knob.at(c, got[0] + (1 if up else -1) * max(got[0], 1) / 10**6).used()
                    assert past != answer
                    assert past == got[1]


def test_moving_an_input_leaves_the_rest_alone():
    c = parse(typed({}, {"success": .7}))
    moved = Knob("cost:1", "", "", Fraction(1)).at(c, Fraction(3))
    assert moved.models[0] == c.models[0]
    assert moved.models[1].cost == 3 and moved.limits == c.limits


# Inputs

def test_success_rate_follows_the_formula():
    raw = typed({"success": .8, "cost": 2}, expert_hours=2, wage=40, scale=1.5, review=3, missed=10)
    assert analyze(raw)["models"][0]["per"]["task"] == pytest.approx(.8 * 80 * 1.5 - 2 - 3 - .2 * 10)


def test_missed_failures_do_not_touch_published_rows():
    before, after = analyze(EXAMPLE), analyze(example(missed=500))
    assert [m["per"] for m in after["models"]] == [m["per"] for m in before["models"]]
    assert any("missed failure is off" in note for note in after["notes"])


def test_review_only_matters_when_doing_nothing_is_better():
    assert analyze(example(review=30))["models"][GLM]["tasks"] == 1000
    got = analyze(example(review=80))
    assert got["total"] == 0 and got["answer"] == ["Leave the tasks undone. No model here is worth more than it costs."]


def test_electricity_counts_only_on_your_own_machine():
    assert analyze(example(electricity=5))["total"] == analyze(EXAMPLE)["total"]
    own = analyze(example(electricity=.36, own_machine=True))
    assert own["models"][GLM]["per"]["task"] == pytest.approx(72.27 - .43 / 3.6 * .36)


def test_machine_hours_need_the_same_machine():
    assert "same kind of machine" in analyze(example(limits={"hours": 1}))["off"]["hours"]
    got = analyze(typed({"success": .9, "seconds": 600}, {"success": .5, "seconds": 60}, limits={"energy": None, "hours": 20}))
    assert got["best"] == {"task": 0, "hour": 1, "mj": 0}
    assert got["models"][1]["tasks"] > got["models"][0]["tasks"] > 0
    unnamed = analyze(typed({"machine": ""}, {"machine": ""}, limits={"hours": 20}))
    assert "hours" in unnamed["off"]


def test_missing_energy_turns_the_limit_off_and_is_not_zero():
    got = analyze(typed({"energy_kj": None}, {}))
    assert "Energy per task is missing for M0" in got["off"]["energy"]
    assert got["models"][0]["per"]["mj"] is None and got["best"]["mj"] is None
    assert got["map"]["cells"] is None
    with pytest.raises(ChoiceError, match="electricity cannot be priced"):
        analyze(typed({"energy_kj": None}, own_machine=True, electricity=.2))


def test_cost_can_come_from_time_and_price():
    got = analyze(typed({"cost": None, "seconds": 1800, "machine_price": 20}))
    assert got["models"][0]["cost"] == 10
    with pytest.raises(ChoiceError, match="cost per task is missing"):
        analyze(typed({"cost": None}))


def test_equal_models_are_not_marked_never_best():
    assert [m["never"] for m in analyze(typed({}, {}))["models"]] == [False, False]
    # More energy makes no difference when energy has no limit, so neither is worse.
    free = analyze(typed({}, {"energy_kj": 300}, limits={"energy": None}))
    assert [m["never"] for m in free["models"]] == [False, False]
    assert [m["never"] for m in analyze(typed({}, {"energy_kj": 300}))["models"]] == [False, True]


@pytest.mark.parametrize("change, words", [
    ({"limits": {"tasks": None, "energy": None}}, "Set at least one limit"),
    ({"wage": "50"}, "Hourly wage must be a number"),
    ({"wage": None}, "Hourly wage is missing"),
    ({"review": -1}, "Review cost must be between"),
    ({"limits": {"tasks": float("nan")}}, "Tasks per day must be a number"),
    ({"models": []}, "Enter 1 to 6 models"),
    ({"models": EXAMPLE["models"][:1] * 2}, "same model and machine"),
    ({"models": [1]}, "Model 1 is not readable"),
    ({"schema_version": 9}, "another version"),
])
def test_bad_inputs_are_named(change, words):
    with pytest.raises(ChoiceError, match=words):
        analyze(example(**change))


def test_small_samples_get_a_range():
    low, high = wilson(Fraction(1, 2), 20)
    assert (low, high) == pytest.approx((.3274, .6726), abs=1e-3)
    got = analyze(typed({"success": .6, "tested": 20}, {"success": .55, "tested": 500}))["models"]
    assert got[0]["sure"]["holds"] is False
    assert got[0]["sure"]["then"] == ["M1 on 8x H100", "M0 on 8x H100"]
    assert got[1]["sure"] is None


# Map

@pytest.mark.parametrize("seed", range(4))
def test_every_map_cell_is_the_best_mix(seed):
    rng = random.Random(seed)
    rows = [{"success": rng.randint(30, 95) / 100, "cost": rng.randint(5, 400) / 100, "energy_kj": rng.randint(20, 600),
             "seconds": rng.randint(20, 900)} for _ in range(4)]
    raw = typed(*rows, limits={"tasks": 1000, "energy": 200, "budget": 900, "hours": 60})
    c, got = parse(raw), analyze(raw)["map"]
    for i in range(0, len(got["cells"]), 7):
        row, col = divmod(i, got["wide"])
        tasks, energy = c.limits["tasks"] * 2 * (2 * col + 1) / 48, c.limits["energy"] * 2 * (2 * row + 1) / 32
        net, use, _ = c.problem()
        worth, _ = solve(net, use, [tasks, energy, c.limits["budget"], c.limits["hours"]])
        rounding = float(sum(map(abs, net)) * tasks) * 5.1e-5       # shares are kept to 4 decimals
        assert float(sum(net[j] * exact(share) for j, share in got["cells"][i]) * tasks) == pytest.approx(float(worth), abs=rounding)


def test_map_agrees_with_the_solver():
    got = analyze(EXAMPLE)["map"]
    assert len(got["cells"]) == got["wide"] * got["high"]
    assert got["most_tasks"] == 2000 and got["most_energy"] == 1000
    for i, cell in enumerate(got["cells"]):
        row, col = divmod(i, got["wide"])
        per_task = got["most_energy"] * (row + .5) / got["high"] / (got["most_tasks"] * (col + .5) / got["wide"])
        want = {GEMMA} if per_task <= .097 else {GLM} if per_task >= .43 else {GLM, GEMMA}
        assert {j for j, _ in cell} == want
        assert sum(share for _, share in cell) == pytest.approx(min(1, per_task / .097), abs=1e-3)
