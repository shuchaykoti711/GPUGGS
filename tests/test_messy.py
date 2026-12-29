"""Exports people really have, in tests/logs. The pool there has 32 GPUs."""
import json
from pathlib import Path

import pytest

from gpuggs.bridge import Session
from gpuggs.cli import main
from gpuggs.fixcost import cost

LOGS = Path(__file__).parent / "logs"
EXAMPLES = Path(__file__).parents[1] / "web/src/generated/examples"


def run(name, gpus=32, **ask):
    """A finished diagnosis, or the reason there is none."""
    s = Session()
    file = LOGS / name if (LOGS / name).exists() else EXAMPLES / name
    info = json.loads(s.read_log(file.read_text()))
    if info["error"]:
        return info
    first = json.loads(s.diagnose(json.dumps({"gpus": gpus, **ask})))
    if first["error"]:
        return first
    while s.diagnose_step():
        pass
    return json.loads(s.diagnosed())


def fix(v, id):
    return next(r for r in v["fixes"]["rows"] if r["id"] == id)


def guess(v, id):
    return next(r for r in v["fixes"]["could"] if r["id"] == id)


def said(capsys, *args):
    """What the command line prints, and its exit code."""
    code = main([str(LOGS / a) if (LOGS / str(a)).is_file() else str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out + out.err


# 1. Total time from submit to finish ranks the fixes.

def shared(name, gpus, slower, **ask):
    """Half of the one-GPU jobs share."""
    v = run(name, gpus, slower=slower, share_range=[.5, .5], **ask)
    return v, guess(v, "share")["ends"][0]


@pytest.mark.parametrize("slower, added, sooner", [(1.2, 190, 106), (1.5, 475, -179), (1.8, 759, -463)])
def test_sharing_that_makes_jobs_finish_later_does_not_win(slower, added, sooner):
    v, r = shared("clean.txt", 32, slower)
    assert (round(v["fixes"]["now_h"] - r["waited_h"]), round(r["run_h"])) == (296, added)
    assert r["total_h"] == pytest.approx(sooner, abs=1) and r["later"] == (sooner < 0) and ("Waiting falls, but jobs finish later overall." in r["trade"]) == r["later"]


def test_sharing_on_the_backfill_example_is_414_hours_worse():
    v, r = shared("example-line.csv", 16, 1.2, policy="fcfs")
    assert (round(v["fixes"]["now_h"] - r["waited_h"]), round(r["run_h"]), round(r["total_h"])) == (353, 767, -414)


def test_a_fix_that_finishes_later_is_never_the_answer():
    row = lambda id, cut, gain, add=0: {"id": id, "name": id.capitalize(), "gpus": add > 0, "add": add, "cut": cut, "gain": gain,
                                        "later": gain < 0, "words": f"{cut:.0%} less"}
    got = cost([row("grow 0", .1, .1, 1), row("idle", .06, .06), row("share", .5, -.2)])
    assert got["lead"] is None and got["answer"].startswith("Grow 0 would help most")
    assert "Share: waiting falls by 50%, but jobs finish later overall." in got["answer"] and "Share" not in got["line"]


def test_fixes_are_ranked_by_total_time_and_stopped_jobs_are_not_a_gain():
    v = run("clean.txt")
    gains = [r["total_h"] for r in v["fixes"]["rows"]]
    assert gains == sorted(gains, reverse=True)
    idle = guess(v, "idle")["ends"][-1]
    assert idle["run_h"] == 0 and idle["stopped"] > 0
    assert idle["total_h"] == pytest.approx(v["fixes"]["now_h"] - idle["waited_h"], abs=.01)
    s = Session()
    page = s.why_report(json.dumps({"view": v, "name": "x", "form": "md"}))
    assert "Submit to finish" in page and "jobs stopped" in page


# 2. A guess is listed apart and is never the main answer.

def test_without_gpu_use_sharing_and_idle_jobs_are_only_listed():
    v = run("clean.txt")
    f = v["fixes"]
    assert not {"idle", "share"} & {r["id"] for r in f["rows"]} and {r["id"] for r in f["could"]} == {"idle", "share"}
    assert [e["at"] for e in guess(v, "share")["ends"]] == [.1, .75] and [e["at"] for e in guess(v, "idle")["ends"]] == [.01, .06]
    assert f["costs"]["lead"] is None and "shar" not in f["answer"] and "idle" not in f["answer"]
    assert "record how much of its GPUs" in f["measure"]
    assert {"idle", "share"} <= {r["id"] for r in f["costs"]["rows"]}        # they still have a price


def test_the_guesses_can_be_changed_and_an_old_setting_still_counts():
    v = run("clean.txt", share_range=[.2, .4], won_back=.05)
    assert [e["at"] for e in guess(v, "share")["ends"]] == [.2, .4] and [e["at"] for e in guess(v, "idle")["ends"]] == [.05]
    assert "share_range must be" in run("clean.txt", share_range=[.4, .2])["error"]


def test_with_gpu_use_they_are_ranked():
    v = run("example-idle.csv", 24)
    assert v["fixes"]["could"] == [] and fix(v, "idle")["draws"] == 1 and v["fixes"]["costs"]["lead"]["id"] == "idle"


def test_the_command_line_says_they_are_guesses(capsys):
    code, out = said(capsys, "diagnose", "clean.txt", "--gpus", 32)
    assert code == 0 and "Could help, but your log cannot show how much" in out and "10% of one-GPU jobs sharing, a guess" in out
    code, out = said(capsys, "diagnose", "clean.txt", "--gpus", 32, "--share", "0.1", "--won-back", "0.02,0.04")
    assert "10% of one-GPU jobs sharing" in out and "75%" not in out and "4% of GPU time held by idle jobs" in out
