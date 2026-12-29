"""Exports people really have, in tests/logs. The pool there has 32 GPUs."""
import json
from pathlib import Path

import pytest

from gpuggs.bridge import Session
from gpuggs.cli import main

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


def said(capsys, *args):
    """What the command line prints, and its exit code."""
    code = main([str(LOGS / a) if (LOGS / str(a)).is_file() else str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out + out.err


# 1. Total time from submit to finish ranks the fixes.

def shared(name, gpus, slower, **ask):
    """Sharing on a log, as if its GPU use were known, so that it is ranked with the rest."""
    v = run(name, gpus, slower=slower, **ask)
    return v, fix(v, "share")


@pytest.mark.parametrize("slower, added, sooner", [(1.2, 190, 106), (1.5, 475, -179), (1.8, 759, -463)])
def test_sharing_that_makes_jobs_finish_later_does_not_win(slower, added, sooner):
    v, r = shared("clean.txt", 32, slower)
    assert (round(v["fixes"]["now_h"] - r["waited_h"]), round(r["run_h"])) == (296, added)
    assert r["total_h"] == pytest.approx(sooner, abs=1) and r["later"] == (sooner < 0) and ("Waiting falls, but jobs finish later overall." in r["trade"]) == r["later"]
    if r["later"]:
        assert "Letting small jobs share" not in v["fixes"]["answer"] and v["fixes"]["costs"]["lead"]["id"] != "share"


def test_sharing_on_the_backfill_example_is_414_hours_worse():
    v, r = shared("example-line.csv", 16, 1.2, policy="fcfs")
    assert (round(v["fixes"]["now_h"] - r["waited_h"]), round(r["run_h"]), round(r["total_h"])) == (353, 767, -414)
    assert v["fixes"]["rows"][-1]["id"] == "share"


def test_fixes_are_ranked_by_total_time_and_stopped_jobs_are_not_a_gain():
    v = run("clean.txt")
    gains = [r["total_h"] for r in v["fixes"]["rows"]]
    assert gains == sorted(gains, reverse=True)
    idle = fix(v, "idle")
    assert idle["run_h"] == 0 and idle["stopped"] > 0
    assert idle["total_h"] == pytest.approx(v["fixes"]["now_h"] - idle["waited_h"], abs=.01)
    s = Session()
    page = s.why_report(json.dumps({"view": v, "name": "x", "form": "md"}))
    assert "Submit to finish" in page and "jobs stopped" in page
