"""Schedules small enough to check by hand. The first is the example in docs/engine.md."""
import runpy
from pathlib import Path

import pytest

from gpuggs import POLICIES, RANKS, Job, simulate

# 4 GPUs. A holds 3 until t=10. B needs all 4, so it must wait for A.
A, B = Job(0, 10, 3, 10), Job(1, 5, 4, 5)


def starts(jobs, gpus, policy):
    return list(simulate(jobs, gpus, policy).starts)


def test_fcfs_head_blocks_a_job_that_would_fit():
    short = Job(2, 6, 1, 6)
    assert starts([A, B, short], 4, "fcfs") == [0, 10, 15]


def test_easy_fills_the_gap_without_delaying_the_head():
    short = Job(2, 6, 1, 6)                       # 2 + 6 = 8, done before B's reservation at 10
    assert starts([A, B, short], 4, "easy") == [0, 10, 2]


def test_easy_refuses_a_job_that_would_delay_the_head():
    long = Job(2, 9, 1, 9)                        # 2 + 9 = 11, one second too long
    assert starts([A, B, long], 4, "easy") == [0, 10, 15]


def test_easy_allows_a_long_job_on_spare_gpus():
    head = Job(1, 5, 3, 5)                        # leaves one GPU unused at t=10
    long = Job(2, 100, 1, 100)
    assert starts([A, head, long], 4, "easy") == [0, 10, 2]


def test_spare_gpus_are_spent_only_once():
    head = Job(1, 5, 3, 5)
    a = Job(0, 10, 2, 10)                         # 2 GPUs free now, but only 1 spare at t=10
    longs = [Job(2, 100, 1, 100), Job(3, 100, 1, 100)]
    assert starts([a, head, *longs], 4, "easy") == [0, 10, 2, 15]


def test_jobs_ending_together_all_count_toward_spare():
    pair = [Job(0, 10, 2, 10), Job(0, 10, 1, 10)]
    head, long = Job(1, 5, 2, 5), Job(2, 100, 1, 100)
    assert starts([*pair, head, long], 4, "easy")[2:] == [10, 2]
    assert starts([*pair[::-1], head, long], 4, "easy")[2:] == [10, 2]


def test_overestimates_hide_a_usable_gap():
    padded = Job(2, 6, 1, 60)
    assert starts([A, B, padded], 4, "easy") == [0, 10, 15]
    assert starts([A, B, padded], 4, "easy_oracle") == [0, 10, 2]


def test_underestimates_can_delay_the_head():
    optimistic = Job(2, 20, 1, 6)                 # claims 6, runs 20
    assert starts([A, B, optimistic], 4, "easy") == [0, 22, 2]


def test_job_that_outlives_its_estimate_keeps_its_gpus():
    late = Job(0, 100, 3, 10)
    assert starts([late, B, Job(50, 5, 1, 5)], 4, "easy") == [0, 100, 105]


def test_sjf_runs_short_jobs_first_and_can_starve():
    long, short = Job(1, 50, 4), Job(2, 1, 4)
    assert starts([Job(0, 10, 4), long, short], 4, "sjf_oracle") == [0, 11, 10]


def test_finish_and_arrival_at_the_same_instant():
    assert starts([Job(0, 10, 4), Job(10, 1, 4)], 4, "fcfs") == [0, 10]


def test_equal_submit_times_keep_input_order():
    assert starts([Job(0, 5, 1), Job(0, 1, 1)], 1, "fcfs") == [0, 5]


def test_unsorted_input_returns_results_in_input_order():
    assert starts([Job(5, 1, 1), Job(0, 10, 1)], 1, "fcfs") == [10, 0]


def test_easy_refuses_to_peek_at_runtimes():
    with pytest.raises(ValueError, match="no estimate"):
        simulate([Job(0, 1, 1)], 1, "easy")


@pytest.mark.parametrize("bad", [
    lambda: simulate([Job(0, 1, 5)], 4), lambda: simulate([], 0), lambda: simulate([], 1, "magic"),
    lambda: Job(0, 0, 1), lambda: Job(0, 1, 0), lambda: Job(float("nan"), 1, 1), lambda: Job(0, 1, 1, -1)])
def test_bad_input_is_rejected(bad):
    with pytest.raises(ValueError):
        bad()


def test_empty_workload():
    assert starts([], 4, "easy") == []


def test_a_new_rule_takes_two_lines(monkeypatch):
    """examples/new_rule.py: 4 GPUs busy until 10, then the job that asks for the fewest GPUs goes first."""
    for table in (POLICIES, RANKS):
        monkeypatch.setitem(table, "smallest", None)      # so the entries are gone after this test
    runpy.run_path(str(Path(__file__).parents[1] / "examples/new_rule.py"))
    jobs = [Job(0, 10, 4), Job(1, 5, 4), Job(2, 5, 2), Job(3, 5, 1), Job(4, 5, 2)]
    # At 10 the one-GPU job starts, then the first two-GPU job. The second needs 2 with 1 free, so it waits until 15.
    assert starts(jobs, 4, "smallest") == [0, 20, 10, 10, 15]
