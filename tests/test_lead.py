"""The cheapest fix that gets most of the benefit comes first, and staff time costs the same everywhere."""
import copy
import json
from pathlib import Path

import pytest

from gpuggs.economics import STAFF_HOURS, leading, staff_cost
from gpuggs.fixcost import cost
from gpuggs.scenario import DEFAULT, ScenarioError, parse
from gpuggs.study import Study

SHIPPED = Path(__file__).parents[1] / "web/src/generated/examples"


def row(id, cut, add=0, **more):
    return {"id": id, "name": id.capitalize(), "gpus": add > 0, "add": add, "cut": cut, "words": f"{cut:.0%} less"} | more


def test_the_rule_by_hand():
    options = {"rent": (100, 50), "backfill": (90, 5), "code": (95, 20)}
    assert leading(options, ["backfill", "code"]) == "backfill"         # both get 90%, and it costs less
    assert leading(options, ["backfill", "code"], .91) == "code"
    assert leading(options, ["backfill", "code"], 1) == "rent"
    assert leading({"rent": (-1, 5), "keep": (0, 0)}, []) == "keep" and leading({}, []) is None


def backfill(**more):
    raw = copy.deepcopy(DEFAULT) | {"replicates": 2, "demand": [{"name": "same", "multiplier": 1}],
                                    "options": [{"kind": "keep"}, {"kind": "reschedule"}]} | more
    raw["pool"] = raw["pool"] | {"policy": "fcfs"}
    return parse(raw)


def test_backfill_costs_the_same_on_every_page():
    here = Study(backfill()).run().price()["scenarios"][0]["options"][1]["cash"]
    there = cost([row("backfill", .5)])["rows"][0]["month"]
    assert here == pytest.approx(there, abs=1e-3) and here == pytest.approx(staff_cost(8, 1, 100, .1, 3), abs=1e-3)
    prices = {"wage": 50, "hours": {"backfill": [20, 2]}}
    here = Study(backfill(staff=prices)).run().price()["scenarios"][0]["options"][1]["cash"]
    assert here == pytest.approx(cost([row("backfill", .5)], prices)["rows"][0]["month"], abs=1e-3)


@pytest.mark.parametrize("bad", [{"staff": {"wage": -1}}, {"staff": {"hours": {"nope": [1, 1]}}}, {"staff": 5},
                                 {"enough": .2}, {"enough": "x"}])
def test_bad_values_are_refused(bad):
    with pytest.raises(ScenarioError):
        backfill(**bad)


def test_the_startup_leads_with_backfill_and_names_renting_second():
    d = json.loads((SHIPPED / "example-lab.json").read_text())["view"]
    k = d["v_grid"].index(d["v"])
    act, today = d["action"][k], next(s for s in d["scenarios"] if s["multiplier"] == 1)
    assert today["cells"][k]["lead"] == "Switch to backfill" and today["cells"][k]["best"] == "Rent after 4 h"
    assert act["do"].startswith("Switch to backfill. It needs no new hardware") and act["second"].startswith("Highest gain: Rent")


def test_which_fix_follows_the_same_rule():
    near = cost([row("grow 0", .5, 1), row("backfill", .46), row("idle", .2)])
    assert near["lead"]["id"] == "backfill" and "gets most of the benefit" in near["answer"] and "Grow 0" in near["answer"]
    far = cost([row("grow 0", .5, 1), row("backfill", .3)])
    assert far["lead"] is None and far["answer"].startswith("Grow 0 would help most") and "Compare buying" in far["next"]
    assert cost([row("grow 0", .5, 1), row("backfill", .3)], {"enough": .5})["lead"]["id"] == "backfill"


def test_a_fix_that_big_jobs_pay_for_never_leads_and_says_so_first():
    big = {"big_before": 10, "big_after": 19}
    got = cost([row("small", .5, harm=True, big=big), row("backfill", .3), row("grow 0", .1, 1)])
    assert got["lead"]["id"] == "backfill"
    assert "Small would do more, 50% less" in got["answer"] and "big jobs would wait 90% longer" in got["answer"]
    alone = cost([row("small", .5, harm=True, big=big)])
    assert alone["lead"] is None and "But big jobs would wait 90% longer" in alone["answer"] and "Ask the people" in alone["next"]


def test_true_run_times_are_a_ceiling_without_a_price():
    got = cost([row("small_known", .8, ceiling=True), row("backfill", .3)])
    assert got["lead"]["id"] == "backfill" and [r["id"] for r in got["rows"]] == ["backfill"]
    assert "small" in STAFF_HOURS and "small_known" not in STAFF_HOURS


@pytest.mark.parametrize("name", ["full", "idle", "line"])
def test_the_list_of_pools_can_repeat_what_which_fix_says(name):
    c = json.loads((SHIPPED / f"example-{name}.json").read_text())["diagnosis"]["fixes"]["costs"]
    assert {"idle": "Stop idle jobs", "line": "Use backfill", "full": None}[name] == (c["lead"] and c["lead"]["name"])
