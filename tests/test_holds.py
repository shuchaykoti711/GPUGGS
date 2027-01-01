"""Whether the answer holds up at every guess, docs/spec.md section 13. Gains are made up, so each rule is seen alone."""
import json

import pytest
from test_messy import run, said

from gpuggs.bridge import Session
from gpuggs.fixcost import cost

HOLDS, NONE = "This answer holds up at every guess we tried.", "No guess affects this answer."


def row(id, gain, **more):
    add = more.pop("add", 0)
    return {"id": id, "name": f"{add} more GPUs" if add else id.capitalize(), "gpus": add > 0, "add": add, "cut": gain, "gain": gain,
            "words": f"{gain:.0%} less"} | more


def slowed(*gains, weak=False):
    return [{"slower": s, "gain": g, "cut": g, "total_h": 100 * g, "weak": weak} for s, g in zip((1.2, 1.5, 1.7), gains, strict=False)]


def share(*gains):
    """Sharing in a log with GPU use, so it is ranked."""
    return row("share", gains[0], slowed=slowed(*gains))


def shares(low, high, **more):
    """Sharing in a log without GPU use, at 10% and 75%."""
    ends = [row("share", x[0], at=at, slowed=slowed(*x, **more)) for at, x in ((.1, low), (.75, high))]
    return ends[0] | {"guess": True, "ends": ends}


def idles(low, high, **more):
    ends = [row("idle", x, at=at, **more) for at, x in ((.01, low), (.06, high))]
    return ends[0] | {"guess": True, "ends": ends}


def line(*rows, **prices):
    got = cost(sorted(rows, key=lambda r: -r["gain"]), prices, True)["holds"]
    return got and got["line"]


NOTHING = (0, 0, 0)


def test_an_answer_that_wins_everywhere_holds_up_and_lists_the_guesses():
    got = cost([row("backfill", .5), idles(.01, .1), shares((.1, 0, -.1), (.3, .2, -.5))], None, True)["holds"]
    assert got["line"] == HOLDS
    assert got["note"] == ("Guesses tried: shared jobs run 1.2x, 1.5x or 1.7x as long; 10% or 75% of one-GPU jobs share; "
                           "idle jobs hold 1% or 6% of GPU time. This covers only those.")


def test_with_gpu_use_it_says_what_was_not_varied():
    got = cost([row("idle", .5), share(.3, .2, .1)], None, True)["holds"]
    assert got["line"] == HOLDS and got["note"].endswith("The share of jobs that would share was not varied.")


def test_enough_is_ninety_percent_of_the_best_gain_and_can_be_moved():
    rows = lambda x: (row("backfill", .45), idles(.01, x), shares(NOTHING, NOTHING))
    assert line(*rows(.5)) == HOLDS             # 0.45 is exactly 90% of 0.5
    assert line(*rows(.51)) == "This answer changes if idle jobs hold 6% of GPU time. Stopping idle jobs would win there."
    assert line(*rows(.51), enough=.8) == HOLDS and "changes" in line(*rows(.5), enough=1)


def test_sharing_that_stops_saving_time_changes_the_answer():
    assert line(share(.3, .1, -.05)) == ("This answer changes if shared jobs run 1.7x as long. No fix that we tried would help "
                                         "enough there.")
    assert line(share(.3, .1, .082), row("backfill", .09)) == HOLDS         # 90% of 0.09 is 0.081
    assert line(share(.3, .1, .08), row("backfill", .09)) == (
        "This answer changes if shared jobs run 1.7x as long. Backfill would win there.")
    assert line(share(.3, .1, .06), row("backfill", .2)) == (
        "This answer changes if shared jobs run 1.5x or 1.7x as long. Backfill would win there.")


def test_one_guess_is_named_alone_and_two_together():
    back = row("backfill", .2)
    at = lambda low, high: line(back, shares(low, high)).removeprefix("This answer changes if ").split(". ")[0]
    assert at(NOTHING, (.5, 0, 0)) == "75% of one-GPU jobs share and run 1.2x as long"
    assert at(NOTHING, (.5, .4, 0)) == "75% of one-GPU jobs share and run 1.2x or 1.5x as long"
    assert at(NOTHING, (.5, .4, .3)) == "75% of one-GPU jobs share"                          # however much it slows them
    assert at((.5, 0, 0), (.5, 0, 0)) == "shared jobs run 1.2x as long"                      # however many share
    assert at((.5, 0, 0), (.5, .4, 0)) == "shared jobs run 1.2x as long, or if 75% of one-GPU jobs share and run 1.5x as long"
    assert at((.5, .4, .3), (.5, .4, .3)) == "10% or 75% of one-GPU jobs share"


def test_each_winner_is_named():
    got = line(row("backfill", .2), idles(.01, .4), shares(NOTHING, (.5, 0, 0)))
    assert got == ("This answer changes if idle jobs hold 6% of GPU time. Stopping idle jobs would win there. It also changes if 75% "
                   "of one-GPU jobs share and run 1.2x as long. Letting small jobs share a GPU would win there.")


def test_fixes_that_cannot_be_the_answer_do_not_count():
    """At 1.7x sharing gains 0.1. Each of these would beat it, if it counted."""
    for other in (row("limits", .25, ceiling=True), row("backfill", .25, weak=True),
                  row("small", .25, harm=True, big={"big_before": 1, "big_after": 2})):
        assert line(share(.3, .2, .1), other) == HOLDS
        assert "changes" in line(share(.3, .2, .1), row(other["id"], .25))
    weak = lambda on: line(row("backfill", .2), shares(NOTHING, (.5, 0, 0), weak=on), idles(0, .5, weak=on))
    assert weak(True) == HOLDS and "changes" in weak(False)


def test_an_answer_about_fixes_without_new_gpus_is_compared_only_with_those():
    """With enough at 50%, sharing leads and the answer speaks only of fixes that need no new GPUs."""
    rows = share(.2, .12, .06), row("grow 0", .3, add=2)
    got = cost(list(rows[::-1]), {"enough": .5}, True)
    assert got["answer"].startswith("Of the fixes that need no new GPUs") and got["holds"]["line"] == HOLDS
    gone = line(share(.2, .12, -.06), rows[1], enough=.5)
    assert gone.endswith("1.7x as long. No fix without new GPUs that we tried would help enough there.")


def test_more_gpus_change_when_a_fix_without_them_is_near_enough():
    grow = row("grow 1", .3, add=3), row("grow 0", .295, add=2)
    assert cost([*grow, row("idle", .1)], None, True)["answer"].startswith("3 more GPUs would help most")
    other = lambda x: line(*grow, row("small", .1), idles(.01, x), shares(NOTHING, NOTHING))
    assert other(.26) == HOLDS          # under 90% of 0.3, and another number of GPUs is never compared
    assert other(.28) == "This answer changes if idle jobs hold 6% of GPU time. Stopping idle jobs would win there."


def test_no_guess_no_answer_and_old_results():
    assert line(row("backfill", .5), row("grow 0", .2, add=1)) == NONE
    assert line(row("backfill", .01), idles(.01, .4)) is None                       # the answer names no fix
    assert line(row("backfill", .5, weak=True), idles(.01, .4)) is None
    assert cost([row("backfill", .5)])["holds"] is None                             # the other slowdowns are not in yet
    old = json.loads(Session().why_costs(json.dumps({"rows": [row("backfill", .5)], "prices": {}})))
    assert old["costs"]["holds"] is None


def test_prices_can_change_the_line_without_a_replay():
    """At 1.5x two fixes are near enough, and the cheaper one wins."""
    rows = share(.5, .1, .1), row("backfill", .3), row("idle", .31)
    assert "Backfill would win" in line(*rows) and "Stopping idle jobs would win" in line(*rows, hours={"idle": [0, 0]})


def test_it_never_claims_proof():
    for rows in ([row("backfill", .5), shares(NOTHING, (.9, 0, 0))], [row("idle", .5), share(.1, .1, .1)]):
        got = cost(rows, None, True)
        assert not any(x in json.dumps(got["holds"]).lower() for x in ("prove", "proof", "safe", "certain"))
        assert "only those" in got["holds"]["note"]


GUESSED = "Run times were guessed too, and that guess was not varied."
LIMITED = "Run times came from the time limits, and those were not varied."


@pytest.mark.parametrize("times, words", [("history", GUESSED), ("limits", LIMITED)])
def test_smallest_jobs_first_says_where_run_times_came_from(times, words):
    note = lambda *rows: cost(sorted(rows, key=lambda r: -r["gain"]), None, True)["holds"]["note"]
    small = lambda x: row("small", x, times=times)
    assert note(small(.5), share(.1, .1, .1)).endswith(words)                  # it is the answer
    assert note(share(.5, .1, .1), small(.3)).endswith(words)                  # it wins after a change
    for other in (note(row("idle", .5), share(.1, .1, .1), small(.2)), note(share(.5, .1, .1), small(.1), row("backfill", .3))):
        assert "Run times" not in other                                        # it does neither


def test_guessed_run_times_are_a_guess_even_when_nothing_else_is():
    got = lambda times: cost([row("small", .5, times=times)], None, True)["holds"]
    assert got("history") == {"line": "No other guess affects this answer.", "note": GUESSED}
    assert got("limits") == {"line": NONE, "note": LIMITED}


def test_a_real_log_knows_where_its_run_times_came_from():
    times = lambda name: next(r["times"] for r in run(name)["fixes"]["rows"] if r["id"] == "small")
    assert times("clean.txt") == "limits" and times("othercols.txt") == "history"


# On real exports

@pytest.fixture(scope="module")
def clean():
    return run("clean.txt")


def test_a_log_where_it_changes(clean, capsys):
    want = ("This answer changes if idle jobs hold 6% of GPU time. Stopping idle jobs would win there. It also changes if 75% of "
            "one-GPU jobs share and run 1.2x as long. Letting small jobs share a GPU would win there.")
    assert clean["fixes"]["costs"]["holds"]["line"] == want
    _, out = said(capsys, "diagnose", "clean.txt", "--gpus", 32)
    assert out.splitlines()[2].startswith(want)         # right under the replay's answer
    for form in ("md", "html"):
        page = Session().why_report(json.dumps({"view": clean, "name": "x", "form": form}))
        assert want in page
    del clean["fixes"]["costs"]["holds"]                # saved by an older build
    assert "This answer" not in Session().why_report(json.dumps({"view": clean, "name": "x", "form": "md"}))


def test_a_log_where_it_holds_up():
    assert run("example-idle.csv", 24)["fixes"]["costs"]["holds"]["line"] == HOLDS
