"""Cost per right answer. The two checks are in docs/math.md. Also: every example still gives the answer its story promises."""
import json
from pathlib import Path

import pytest

from gpuggs.modelpick import EXAMPLE, PickError, analyze, dollars

WEB = Path(__file__).parents[1] / "web"


def m(name, right, tested, seconds=None, price=None, watts=None):
    return {"name": name, "right": right, "tested": tested, "seconds": seconds, "price": price, "watts": watts}


LOCAL = [m("Big", 21, 24, 40, watts=300), m("Small", 18, 24, 12, watts=300)]


def test_api_prices():
    c = analyze(EXAMPLE | {"hours": None, "models": [m("A", 80, 100, price=.002), m("B", 90, 100, price=.02)]})["costs"]
    assert [round(r["per_1000"], 2) for r in c["rows"]] == [2.5, 22.22]
    assert c["more"]["dollars"] == pytest.approx(.18) and c["extra"] == "Each extra right answer costs about $0.18."


def test_local_power():
    c = analyze(EXAMPLE | {"kwh": .17, "models": LOCAL})["costs"]
    assert [round(r["per_1000"], 3) for r in c["rows"]] == [.648, .227]
    assert c["more"]["dollars"] == pytest.approx(.0032, abs=5e-5) and c["more"]["seconds"] == pytest.approx(224)
    assert c["extra"] == ("Each extra right answer costs about $0.0032 and 224 seconds. The scores are too close to call, so the "
                          "difference may not be real.")
    assert "leaves out the computer" in c["notes"][0]


def test_nothing_entered_changes_nothing():
    plain = analyze(EXAMPLE)
    assert plain["costs"] is None
    old = {k: x for k, x in EXAMPLE.items() if k != "kwh"}      # a link made before the field existed
    assert analyze(old) == plain
    priced = analyze(EXAMPLE | {"kwh": .17, "models": LOCAL})
    assert {k: x for k, x in priced.items() if k != "costs"} == {k: x for k, x in plain.items() if k != "costs"}


def test_local_and_api_share_a_money_limit():
    rows = [m("API", 184, 200, 2, .012), m("Local", 162, 200, 3, watts=300)]
    got = analyze(EXAMPLE | {"models": rows, "tasks": 10000, "hours": None, "budget": 50, "kwh": .17})
    a, b = got["counts"]
    electricity = 300 * 3 / 3.6e6 * .17
    assert a + b == 10000 and a * .012 + b * electricity <= 50 < (a + 1) * .012 + (b - 1) * electricity
    with pytest.raises(PickError, match="price per kWh"):
        analyze(EXAMPLE | {"models": rows, "budget": 50})


def test_odd_cases_have_plain_words():
    cheaper = analyze(EXAMPLE | {"hours": None, "models": [m("A", 90, 100, price=.01), m("B", 80, 100, price=.02)]})["costs"]
    assert cheaper["extra"].startswith("A gets more right and costs less per task.")
    none = analyze(EXAMPLE | {"hours": None, "models": [m("A", 90, 100, price=.01), m("B", 0, 100, price=.02)]})["costs"]
    assert none["rows"][1]["words"] == "None right" and none["rows"][1]["per_1000"] is None
    unknown = analyze(EXAMPLE | {"models": LOCAL})["costs"]
    assert unknown["rows"][0]["words"] == "Not known" and "Enter a price per kWh" in unknown["notes"][0]
    assert [dollars(x) for x in (0, .1, .18, .648, .0031733, 2.5, 1234.5)] == \
        ["$0.00", "$0.10", "$0.18", "$0.648", "$0.0032", "$2.50", "$1,234"]


# The stories

def shipped(name):
    return json.loads((WEB / f"src/generated/examples/{name}.json").read_text())


def test_stuck_jobs_beside_free_gpus():
    d = shipped("example-line")["diagnosis"]
    assert d["why"]["free_share"] > .5 and "Use backfill first" in d["why"]["next"] and d["why"]["waited_h"] / d["why"]["jobs"] > 1.9


def test_four_gpu_jobs_that_wait_for_days():
    d = shipped("example-idle")["diagnosis"]
    many = next(r for r in d["why"]["by_size"] if r["who"] == "Multi-GPU jobs")
    top = d["fixes"]["rows"][0]
    assert many["mean_h"] > 48 and d["why"]["held"]["share"] > .1
    assert top["id"] == "idle" and top["cut"] > .5 and "Stop idle jobs" in d["fixes"]["costs"]["line"]


def test_the_startup_should_change_the_queue_first():
    data = shipped("example-lab")
    fix, rent, buy = data["view"]["ways"][data["view"]["v_grid"].index(data["scenario"]["v"])]
    assert round(fix["cost"], 2) == 125.65 and rent["gain"] > fix["gain"] > .9 * rent["gain"] and fix["gain"] > buy["gain"]


def test_the_model_questions():
    cases = {x["id"]: x["result"] for x in json.loads((WEB / "src/generated/pick-cases.json").read_text())}
    for x in json.loads((WEB / "pick-examples.json").read_text()):
        assert analyze(EXAMPLE | x["inputs"]) == cases[x["id"]]
        assert cases[x["id"]]["state"] == "enough" and cases[x["id"]]["undone"] == 0
    assert "not enough money to use API for all" in cases["tickets"]["expect"]
    assert "not enough time to use Bigger version for all" in cases["overnight"]["expect"]
