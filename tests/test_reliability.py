import pytest
from logs import csv_text, history

from gpuggs.importer import prepare, read_log
from gpuggs.reliability import DISCLAIMER, decide, grade


def graded(policy="easy", days=120, columns=None, **kwargs):
    jobs, starts = history(days=days, **kwargs)
    ready = prepare(read_log(csv_text(jobs, starts, *([columns] if columns else []))), 8)
    return grade(ready, 8, policy)


def test_a_log_made_by_the_same_scheduler_is_supported():
    g = graded()
    assert g["grade"] == "supported" and len(g["windows"]) == 4
    assert g["median_factor"] == pytest.approx(1, abs=.02)
    assert g["note"] == DISCLAIMER


def test_history_estimates_skip_the_first_window():
    g = graded(columns=("submit", "start", "runtime_s", "gpus", "user"))
    assert len(g["windows"]) == 3 and g["grade"] != "supported"


def test_no_start_times_is_not_supported():
    g = graded(columns=("submit", "runtime_s", "gpus", "user"))
    assert g["grade"] == "not_supported" and "start times" in g["reason"] and g["windows"] == []


def test_the_wrong_scheduler_scores_worse():
    assert graded("fcfs")["median_factor"] > graded("easy")["median_factor"]


@pytest.mark.parametrize("n,factor,zero,expected", [
    (4, 1.5, 5, "supported"), (4, 1.51, 5, "caution"), (3, 1.2, 5, "caution"), (2, 2.0, 5, "caution"), (2, 2.01, 5, "not_supported"),
    (1, 1.0, 5, "not_supported"), (4, 1.2, 1.2, "not_supported"), (0, None, None, "not_supported")])
def test_thresholds(n, factor, zero, expected):
    verdict, reason = decide(n, factor, zero)
    assert verdict == expected and reason


def test_a_pool_that_never_queued_cannot_be_checked():
    g = graded(load=.02)
    assert g["grade"] == "not_supported" and "zero wait" in g["reason"]
