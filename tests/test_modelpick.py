import json
import random
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

from gpuggs.modelchoice import whole_tasks
from gpuggs.modelpick import EXAMPLE, PickError, analyze, newcombe, parse, read_results, sign_test

FILES = Path(__file__).parent / "ipw"


def model(name, right, tested, seconds=None, price=None, watts=None):
    return {"name": name, "right": right, "tested": tested, "seconds": seconds, "price": price, "watts": watts}


def ask(**changes):
    return analyze(EXAMPLE | changes)


def pair(a, b):
    return parse(EXAMPLE | {"models": [model("A", *a, 1), model("B", *b, 1)]}).models


# The check values from the request

def test_likely_ranges():
    big, small = ask()["models"]
    assert [round(100 * x, 1) for x in (big["low"], big["high"], small["low"], small["high"])] == [72.5, 94.9, 58.5, 86.5]


@pytest.mark.parametrize("a, b, points, clear", [
    ((21, 24), (18, 24), (12.5, -6.4, 30.6), False),
    ((12, 12), (11, 12), (8.3, -11.2, 30.1), False),
    ((210, 240), (180, 240), (12.5, 6.7, 18.3), True)])
def test_difference_between_two_scores(a, b, points, clear):
    low, high = newcombe(*pair(a, b))
    gap = ask(models=[model("A", *a, 1), model("B", *b, 1)])["gap"]
    assert (round(gap["points"], 1), round(100 * low, 1), round(100 * high, 1)) == points
    assert gap["clear"] is clear
    assert gap["words"].startswith("A is clearly better." if clear else "You cannot yet say which model is more accurate.")


@pytest.mark.parametrize("tasks, counts, right, state, risk, more", [
    (3000, [0, 2400], 1800, "enough", 0, None),
    (1000, [600, 400], 825, "more", 83.8, 88),
    (500, [500, 0], 437.5, "more", 69.9, 88)])
def test_worked_example(tasks, counts, right, state, risk, more):
    got = ask(tasks=tasks)
    assert (got["counts"], got["right"], got["state"], round(got["at_risk"], 1), got["more"]) == (counts, right, state, risk, more)
    if more:
        assert got["other"] == "all Small" and "all Small" in got["verdict"]


def test_matched_prompts():
    assert (round(sign_test(5, 2), 3), round(sign_test(10, 2), 3)) == (.453, .039)
    assert sign_test(0, 0) == 1
    same = [model("A", 30, 40, 1), model("B", 22, 40, 1)]
    assert ask(models=same, matched=[10, 2])["gap"]["clear"] is True
    # Counts that do not fit the scores belong to other numbers, so they are left out.
    assert ask(models=same, matched=[5, 2])["gap"]["p"] is None
    assert ask(models=same, matched=[10, 2], different=True)["gap"]["p"] is None


def test_money_limit():
    got = ask(models=[model("Cheap", 160, 200, price=.002), model("Better", 180, 200, price=.02)], tasks=10000, hours=None, budget=50)
    assert (got["counts"], got["undone"], got["state"], got["at_risk"]) == ([8334, 1666], 0, "enough", 0)


# The method, against slow and obvious versions of it

def small_case(rng, most):
    n = rng.choice([2, 2, 3])
    rows = []
    for i in range(n):
        tested = rng.randint(4, 60)
        rows.append(model(f"M{i}", rng.randint(0, tested), tested, rng.randint(1, 9), rng.randint(1, 9) / 100, rng.randint(50, 400)))
    limits = {"hours": rng.randint(5, 60) / 3600, "budget": rng.choice([None, rng.randint(5, 60) / 100]),
              "energy": rng.choice([None, rng.randint(1000, 9000) / 3_600_000])}
    return EXAMPLE | limits | {"models": rows, "tasks": rng.randint(1, most)}


def every_plan(job):
    for counts in product(range(job.tasks + 1), repeat=len(job.models)):
        if all(sum(a * b for a, b in zip(row, counts)) <= cap for row, cap in zip(job.use, job.cap)):
            yield counts


@pytest.mark.parametrize("seed", range(60))
def test_plan_and_risk_against_every_split(seed):
    job = parse(small_case(random.Random(seed), 12))
    plans, worth = list(every_plan(job)), lambda rates, x: sum(a * b for a, b in zip(rates, x))
    rates = [m.rate for m in job.models]
    assert worth(rates, job.measured) == max(worth(rates, x) for x in plans)
    # Low, measured and high for every model, not only the corners.
    grid = list(product(*[(m.span()[0], m.rate, m.span()[1]) for m in job.models]))
    risk = max(max(worth(r, x) for x in plans) - worth(r, job.measured) for r in grid)
    assert job.risk(job.measured, job.corners())[0] == risk
    if risk == 0:
        assert job.holds(job.corners())


@pytest.mark.parametrize("seed", range(40))
def test_prompts_to_settle_against_trying_each_size(seed):
    rng = random.Random(seed)
    job = parse(EXAMPLE | {"tasks": rng.randint(200, 900), "hours": rng.randint(1, 8), "models": [
        model("A", rng.randint(20, 40), 40, rng.randint(10, 60)), model("B", rng.randint(10, 40), 40, rng.randint(5, 40))]})
    if job.holds(job.corners()):
        return
    assert job.more_prompts() == next((n for n in range(8, job.tasks + 1, 8) if job.settles(n)), None)


def test_filling_leftover_time_is_not_another_plan():
    # At other scores the best plan moves a few tasks to use the last seconds. That is no reason to test more.
    for tasks in range(1500, 1600, 7):
        got = ask(tasks=tasks, hours=2.501, models=[model("A", 190, 200, 7), model("B", 80, 200, 5)])
        assert got["state"] == "enough" and got["at_risk"] < 1, tasks


def test_a_clearly_better_model_is_just_used():
    got = ask(tasks=1000, models=[model("New", 27, 30, 8, .001), model("Old", 22, 30, 20, .004)])
    assert (got["state"], got["action"]) == ("best", "Use New for all of it.")
    assert got["verdict"] == "New got more right than Old and is faster and cheaper."
    assert got["risk"] and got["next"] == "Go ahead with New."
    # A price on one side only says nothing about which is cheaper.
    assert ask(tasks=1000, models=[model("New", 27, 30, 8, .001), model("Old", 22, 30, 20)])["state"] != "best"


def test_says_why_the_top_scorer_does_not_get_everything():
    assert ask()["expect"].endswith("There is not enough time to use Big for all of it.")
    assert ask(tasks=500)["expect"].endswith("going by your test.")
    rows = [model("Cheap", 160, 200, price=.002), model("Better", 180, 200, price=.02)]
    money = ask(models=rows, tasks=10000, hours=None, budget=50)
    assert money["expect"].endswith("There is not enough money to use Better for all of it.")


def test_same_score_takes_the_faster_one():
    for order in (1, -1):
        got = ask(tasks=1000, models=[model("Slow", 160, 200, 20), model("Fast", 160, 200, 10)][::order])
        assert got["action"] == "Use Fast for all of it."
        assert got["verdict"] == "Fast scored the same as Slow and is faster."
    few = ask(tasks=1000, models=[model("Slow", 8, 10, 20), model("Fast", 8, 10, 10)])
    assert few["next"].startswith("Test at least 20 prompts")


def test_everything_right_and_nothing_right():
    got = ask(tasks=1000, models=[model("A", 30, 30, 40), model("B", 0, 30, 12)])
    assert (got["counts"], got["state"]) == ([720, 0], "enough")
    assert got["models"][0]["high"] == 1 and got["models"][1]["low"] == 0
    assert ask(models=[model("A", 0, 30, 40), model("B", 0, 30, 12)])["state"] == "none"
    assert ask(hours=0)["state"] == "stuck"


def test_when_testing_cannot_settle_it():
    got = ask(tasks=50)
    assert got["state"] == "unsettled" and "as many prompts as you have tasks" in got["verdict"]
    rows = [model("A", 50, 60, 31, .01, 200), model("B", 45, 60, 17, .004, 150), model("C", 40, 60, 7, .002, 90)]
    raw = EXAMPLE | {"tasks": 3000, "budget": 20, "energy": 2, "models": rows}
    got, job = analyze(raw), parse(raw)
    if got["state"] == "unsettled":
        corners = job.corners()
        assert all(job.risk(got["counts"], corners)[0] <= job.risk(plan, corners)[0] for _, plan, _ in corners)


def test_plan_uses_the_shared_solver():
    job = parse(EXAMPLE | {"tasks": 1000})
    assert whole_tasks([Fraction(7, 8), Fraction(3, 4)], job.use, job.cap).counts == list(job.measured) == [600, 400]


# Inputs and warnings

@pytest.mark.parametrize("change, words", [
    ({"models": [model("A", 5, 4, 1), model("B", 1, 4, 1)]}, "more right than tested"),
    ({"models": [model("A", None, 4, 1), model("B", 1, 4, 1)]}, "A: enter the number right"),
    ({"models": [model("A", 1, 0, 1), model("B", 1, 4, 1)]}, "number tested must be between"),
    ({"models": [model("A", 1.5, 4, 1), model("B", 1, 4, 1)]}, "whole number"),
    ({"models": [model("A", 1, 4, 1), model("A", 1, 4, 1)]}, "same name"),
    ({"models": [model("A", 1, 4, 1)]}, "2 to 4 models"),
    ({"models": [model("A", 1, 4), model("B", 1, 4, 1)]}, "A: enter the seconds per prompt, or clear the hours available"),
    ({"budget": 5}, "enter the price per prompt, or clear the money limit"),
    ({"energy": 5}, "enter the watts, or clear the energy limit"),
    ({"tasks": None}, "number of tasks"), ({"tasks": True}, "must be a number"), ({"schema_version": 2}, "another version")])
def test_bad_inputs_name_the_problem(change, words):
    with pytest.raises(PickError, match=words):
        ask(**change)


def test_blank_is_not_zero():
    free = ask(hours=None, models=[model("A", 21, 24), model("B", 18, 24)])
    assert free["counts"] == [3000, 0]


def test_energy_limit_uses_watts_and_seconds():
    # 100 W for 36 s is 0.001 kWh, so 1 kWh runs 1,000 of them.
    got = ask(hours=None, energy=1, tasks=5000, models=[model("A", 24, 24, 36, watts=100), model("B", 1, 24, 36, watts=100)])
    assert got["counts"] == [1000, 0]


def test_warnings():
    assert ask()["warnings"] == []
    said = " ".join(ask(judged=True, models=[model("A", 8, 10, 1), model("B", 18, 24, 1)])["warnings"])
    assert "Only 10 prompts tested on A." in said and "same prompts" in said and "AI judge" in said


# Files

CSV = "prompt,model,right,seconds\n" + "".join(
    f"p{i},{name},{int(i % 10 < good)},{seconds}\n" for name, good, seconds in (("Big", 9, 40), ("Small", 7, 12)) for i in range(30))


def test_csv():
    got = read_results([{"name": "a.csv", "text": CSV}])
    assert got["models"] == [model("Big", 27, 30, 40), model("Small", 21, 30, 12)]
    assert (got["matched"], got["different"], got["notes"]) == ([6, 0], False, [])
    assert ask(models=got["models"], matched=got["matched"])["gap"]["p"] == sign_test(6, 0)
    assert "p1" not in json.dumps(got)       # prompts never leave the reader
    for other in ("\ufeff" + CSV, CSV.replace(",", ";"), CSV.replace(",", "\t"), CSV.replace("\n", "\r\n")):
        assert read_results([{"name": "a.csv", "text": other}]) == got


def test_csv_with_different_prompts_or_missing_seconds():
    got = read_results([{"name": "a.csv", "text": CSV.replace("p3,Small", "p99,Small")}])
    assert got["different"] is True and got["matched"] is None
    got = read_results([{"name": "a.csv", "text": CSV.replace("p3,Small,1,12", "p3,Small,1,")}])
    assert got["models"][1]["seconds"] is None and "missing on 1 prompt" in got["notes"][0]


@pytest.mark.parametrize("text, words", [
    ("", "Missing: prompt, model, right"), ("prompt,model\n1,a\n", "Missing: right"), (CSV + "p1,Big,1,3\n", "already has a result"),
    ("prompt,model,right\np1,A,maybe\n", "Line 2: right must be 1 or 0"), ("prompt,model,right\n,A,1\n", "prompt is missing"),
    ("prompt,model,right\np1,A,1\n", "results for 1 model"), ("prompt,model,right,seconds\np1,A,1,nan\n", "seconds must be a number"),
    ("prompt,model,right,seconds\np1,A,1,fast\n", "seconds must be a number")])
def test_bad_csv(text, words):
    with pytest.raises(PickError, match=words):
        read_results([{"name": "a.csv", "text": text}])


def test_ipw_files():
    files = [{"name": f"{x}.json", "text": (FILES / f"{x}.json").read_text()} for x in ("run", "bench")]
    got = read_results(files)
    first = got["models"][0]
    assert (first["name"], first["right"], first["tested"], first["seconds"], first["price"]) == ("small-model", 78, 120, 240, .05)
    assert first["watts"] == 137.5       # 33 kJ over 240 s
    assert got["models"][1]["seconds"] is None or got["models"][1]["watts"]
    for bad, words in ((files[:1], "2 to 4"), ([files[0], {"name": "x.csv", "text": CSV}], "one CSV")):
        with pytest.raises(PickError, match=words):
            read_results(bad)
