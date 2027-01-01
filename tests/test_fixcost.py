"""What a fix costs a month, on numbers worked out by hand."""
import json
from pathlib import Path

import pytest
from logs import csv_text, history

from gpuggs.bridge import Session
from gpuggs.cli import main
from gpuggs.economics import monthly_payment
from gpuggs.fixcost import HOURS, OWNERSHIP, WAGE, cost
from gpuggs.importer import ImportProblem


def row(id, cut, add=0, words=None):
    return {"id": id, "name": id.capitalize(), "gpus": add > 0, "add": add, "cut": cut, "words": words or f"{cut:.0%} less"}


def month(got, id):
    return next(r["month"] for r in got["rows"] if r["id"] == id)


def test_gpus_use_the_ownership_formula_and_staff_time_is_hours_times_pay():
    got = cost([row("grow 0", .2, 2), row("idle", .3)])
    assert month(got, "grow 0") == pytest.approx(2 * 1116.60, abs=.01)      # docs/math.md: 1,116.60 for one
    assert month(got, "idle") == pytest.approx(monthly_payment(2400, .1, 3) + 800)
    plain = cost([row("idle", .3)], {"wage": 50, "hours": {"idle": [36, 2]}, "ownership": OWNERSHIP | {"discount_rate": 0}})
    assert month(plain, "idle") == pytest.approx(36 * 50 / 36 + 100)        # 1,800 over 36 months, plus 2 hours


def test_the_line_names_the_cheapest_that_helps_and_the_biggest_drop():
    got = cost([row("grow 0", .5, 1), row("idle", .3), row("backfill", .04)])
    assert got["line"].startswith("Cheapest fix that helps: Idle, about $") and "Biggest drop: Grow 0, 50% less" in got["line"]
    assert "Backfill" not in got["line"]        # under 5% does not count as helping, however cheap
    assert cost([row("idle", .3), row("grow 0", .1, 1)])["line"].endswith("Biggest drop: the same one.")
    assert cost([row("idle", .01), row("share", -.2)])["line"] == "No change here cuts waiting by 5% or more."


def test_a_fix_without_gpus_is_never_called_free():
    got = cost([row(k, .3) for k in HOURS] + [row("grow 0", .2, 1)], {"hours": {k: [0, 0] for k in HOURS}})
    assert "free" not in json.dumps(got).lower()
    assert all(("No new hardware" in r["covers"]) == (r["id"] in HOURS) for r in got["rows"])


@pytest.mark.parametrize("bad", [{"wage": -1}, {"wage": "x"}, {"hours": {"idle": [1]}}, {"hours": {"nope": [1, 1]}},
                                 {"hours": {"idle": [1, None]}}])
def test_bad_prices_are_refused(bad):
    with pytest.raises(ImportProblem):
        cost([row("idle", .3)], bad)
    assert json.loads(Session().why_costs(json.dumps({"rows": [row("idle", .3)], "prices": bad})))["error"]


def test_a_diagnosis_carries_costs_and_what_sharing_adds():
    jobs, starts = history(days=60, load=.8)
    s = Session()
    s.read_log(csv_text(jobs, starts))
    s.diagnose('{"gpus": 8}')
    while s.diagnose_step():
        pass
    v = json.loads(s.diagnosed())
    assert [r["id"] for r in v["fixes"]["costs"]["rows"]] == [
        r["id"] for r in v["fixes"]["rows"] + v["fixes"]["could"] if r["id"] != "small_known"]       # nobody can buy true run times
    assert v["fixes"]["costs"]["wage"] == WAGE
    share = next(r for r in v["fixes"]["could"] if r["id"] == "share")["ends"][-1]
    assert "of waiting and adds" in share["trade"]
    page = s.why_report(json.dumps({"view": v, "name": "x", "form": "html"}))
    assert "What each fix costs" in page and f"{share['run_h']:,.0f} h more" in page
    del v["fixes"]["costs"]         # saved by an older build
    assert "Which fix would help most" in s.why_report(json.dumps({"view": v, "name": "x", "form": "html"}))


def test_no_match_means_no_savings_and_no_costs():
    rows = "".join(f"{i * 3600},{(i + 9) * 3600},3600,1\n" for i in range(1, 41))
    s = Session()
    s.read_log("submit,start,runtime_s,gpus\n0,0,1,1\n" + rows)
    s.diagnose('{"gpus": 4}')
    while s.diagnose_step():
        pass
    v = json.loads(s.diagnosed())
    assert not v["match"]["ok"] and v["fixes"] is None
    assert "a month" not in s.why_report(json.dumps({"view": v, "name": "x", "form": "html"}))


def test_the_command_line_takes_prices(tmp_path, capsys):
    jobs, starts = history(days=60, load=.8)
    path = tmp_path / "jobs.csv"
    path.write_text(csv_text(jobs, starts))
    assert main(["diagnose", str(path), "--gpus", "8", "--hours", "idle=0,1", "--wage", "10"]) == 0
    out = capsys.readouterr().out
    assert "$10 a month" in out and "Cheapest fix that helps" in out
    for wrong in (["--hours", "idle"], ["--hours", "nope=1,1"], ["--wage", "-1"], ["--gpu-price", "-5"]):
        assert main(["diagnose", str(path), "--gpus", "8", *wrong]) == 2 and capsys.readouterr().err


def test_the_first_answer_uses_the_same_prices_as_the_costs(tmp_path, capsys):
    """Full house: 3 more GPUs lead, and with enough at 50% smallest jobs first does. The first answer used to stay the same."""
    log, page = Path(__file__).parents[1] / "web/src/generated/examples/example-full.csv", tmp_path / "x.md"
    own = "Of the fixes that need no new GPUs, putting the smallest jobs first would help most."
    assert main(["diagnose", str(log), "--gpus", "32"]) == 0
    assert capsys.readouterr().out.splitlines()[1].startswith("3 more GPUs")
    assert main(["diagnose", str(log), "--gpus", "32", "--enough", ".5"]) == 0
    assert capsys.readouterr().out.splitlines()[1].startswith(own)
    assert main(["diagnose", str(log), "--gpus", "32", "--enough", ".5", "-o", str(page)]) == 0
    assert own in page.read_text() and "3 more GPUs would help most" not in page.read_text()


def test_a_report_from_the_page_opens_with_the_answer_at_its_own_prices():
    """The page sends the view it has, with new costs beside the answer at the default prices."""
    rows = [row("grow 0", .3, 2), row("idle", .2)]
    v = json.loads((Path(__file__).parents[1] / "web/src/generated/examples/example-full.json").read_text())["diagnosis"]
    v["fixes"]["costs"] = cost(rows, {"enough": .5})
    assert v["fixes"]["costs"]["answer"] != v["fixes"]["answer"]
    page = Session().why_report(json.dumps({"view": v, "name": "x", "form": "md"}))
    assert v["fixes"]["costs"]["answer"] in page and v["fixes"]["answer"] not in page
