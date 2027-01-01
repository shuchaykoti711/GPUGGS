"""The pictures on the How it works page show what the engine and the studies give."""
import json
import sys
from pathlib import Path

import pytest

from gpuggs import Job, simulate

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "web/scripts"))
import how  # noqa: E402

SHIPPED = json.loads((ROOT / "web/src/generated/how.json").read_text())


def test_the_numbers_are_current():
    """If this fails, run python web/scripts/precompute.py --words"""
    assert json.loads(json.dumps(how.numbers())) == SHIPPED


def test_they_agree_with_the_words_on_the_page():
    m, off = SHIPPED["month"], {x["name"]: x["windows"] for x in SHIPPED["helios"]["off"]}
    assert m["price"] - m["resale"] + m["running"] == pytest.approx(1116.60, abs=.02)
    assert all(sum(x) == 251 == len(SHIPPED["helios"]["windows"]) for x in off.values())
    assert [round(sum(x[:2]) / 251, 2) for x in off.values()] == [.82, .68, .51, .16]
    assert sum(x["jobs"] for x in SHIPPED["lengths"]) == pytest.approx(1, abs=.01) == sum(x["time"] for x in SHIPPED["lengths"])


def test_the_three_schedules():
    """A takes 3 of 4 GPUs for 10 hours, B needs all 4, and C needs 1 for 6 hours. In the last one C really runs 20."""
    def starts(policy, real):
        plan = (0, 10, 3, 10), (1, 5, 4, 5), (2, real, 1, 6)
        jobs = [Job(h * 3600, run * 3600, gpus, claim * 3600) for h, run, gpus, claim in plan]
        return [s / 3600 for s in simulate(jobs, 4, policy).starts]
    assert [starts("fcfs", 6), starts("easy", 6), starts("easy", 20)] == [[0, 10, 15], [0, 10, 2], [0, 22, 2]]
