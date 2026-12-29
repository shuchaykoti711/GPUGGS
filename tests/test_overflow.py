"""Cloud overflow: jobs that wait too long leave the queue."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from gpuggs import POLICIES, Job, Overflow, simulate, summarize
from reference import reference

CAP = 8
job = st.builds(Job, submit=st.integers(0, 60), runtime=st.integers(1, 30),
                gpus=st.integers(1, CAP + 2), estimate=st.integers(1, 40))
workloads = st.lists(job, min_size=1, max_size=30)


@pytest.mark.parametrize("policy", POLICIES)
@settings(max_examples=500, deadline=None)
@given(jobs=workloads, max_wait=st.integers(0, 60), provision=st.integers(0, 10))
def test_matches_reference_on_random_workloads(policy, jobs, max_wait, provision):
    r = simulate(jobs, CAP, policy, Overflow(max_wait, provision))
    assert (list(r.starts), list(r.cloud)) == reference(jobs, CAP, policy, (max_wait, provision))
    for j, wait, cloud in zip(jobs, r.waits, r.cloud):
        if j.gpus > CAP:
            assert cloud and wait == provision
        elif cloud:
            assert wait == max_wait + provision
        else:
            assert 0 <= wait <= max_wait


@pytest.mark.parametrize("policy", POLICIES)
@settings(max_examples=200, deadline=None)
@given(jobs=workloads)
def test_huge_limit_equals_no_overflow(policy, jobs):
    jobs = [j for j in jobs if j.gpus <= CAP]
    plain, capped = simulate(jobs, CAP, policy), simulate(jobs, CAP, policy, Overflow(10**9))
    assert plain.starts == capped.starts
    assert not any(plain.cloud) and not any(capped.cloud) and len(plain.cloud) == len(jobs)


def test_zero_limit_sends_every_job_that_cannot_start_at_once():
    jobs = [Job(0, 10, 3), Job(1, 5, 2), Job(2, 5, 1), Job(10, 5, 4)]
    r = simulate(jobs, 4, "fcfs", Overflow(0, 7))
    assert r.cloud == (False, True, False, False)
    assert r.waits == [0, 7, 0, 0]


def test_a_finish_at_the_deadline_wins_over_the_cloud():
    r = simulate([Job(0, 10, 4), Job(2, 1, 4)], 4, "fcfs", Overflow(8))
    assert r.starts == (0, 10) and r.cloud == (False, False)


def test_when_the_head_leaves_the_next_job_starts_at_the_same_instant():
    # The head needs the whole pool and blocks a small job that fits. It leaves at t=5.
    jobs = [Job(0, 100, 3), Job(1, 5, 4), Job(3, 5, 1)]
    r = simulate(jobs, 4, "fcfs", Overflow(4, 2))
    assert r.starts == (0, 7, 5) and r.cloud == (False, True, False)


def test_new_head_gets_a_new_reservation_and_backfill_runs_again():
    # After the 4-GPU head leaves at 5, the 3-GPU job leads. It leaves one GPU spare, so the long job may start.
    jobs = [Job(0, 100, 3), Job(1, 5, 4), Job(3, 5, 3), Job(4, 500, 1)]
    r = simulate(jobs, 4, "easy_oracle", Overflow(4, 0))
    assert r.starts == (0, 5, 7, 5) and r.cloud == (False, True, True, False)


def test_job_larger_than_the_pool_goes_at_once_and_stays_an_error_without_overflow():
    r = simulate([Job(3, 5, 9)], 4, "fcfs", Overflow(50, 6))
    assert r.starts == (9,) and r.cloud == (True,)
    with pytest.raises(ValueError, match="needs 9 GPUs"):
        simulate([Job(3, 5, 9)], 4)


def test_default_provision_is_ten_minutes():
    assert Overflow(0).provision == 600


@pytest.mark.parametrize("bad", [(-1, 0), (0, -1), (float("nan"), 0), (0, float("inf"))])
def test_bad_overflow_is_rejected(bad):
    with pytest.raises(ValueError):
        Overflow(*bad)


def test_allocation_counts_only_owned_gpus():
    s = summarize(simulate([Job(0, 10, 1), Job(0, 10, 1)], 1, "fcfs", Overflow(0, 0)))
    assert s.allocation == 1.0


# A limit on cloud GPUs, and cloud GPUs of another speed.

@pytest.mark.parametrize("policy", POLICIES)
@settings(max_examples=400, deadline=None)
@given(jobs=workloads, max_wait=st.integers(0, 40), provision=st.integers(0, 10), most=st.integers(CAP + 2, 14),
       small=st.integers(1, 6), speed=st.sampled_from([.5, 1, 2, 4]))
def test_limited_cloud_matches_reference(policy, jobs, max_wait, provision, most, small, speed):
    for limit, some in ((most, jobs), (small, [j for j in jobs if j.gpus <= CAP])):
        r = simulate(some, CAP, policy, Overflow(max_wait, provision, limit, speed))
        assert (list(r.starts), list(r.cloud)) == reference(some, CAP, policy, (max_wait, provision, limit, speed))
        away = [(s - provision, e, j.gpus) for j, s, e, c in zip(some, r.starts, r.ends, r.cloud) if c]
        assert all(sum(g for a, b, g in away if a <= t < b) <= limit for t, _, _ in away)


@pytest.mark.parametrize("policy", POLICIES)
@settings(max_examples=200, deadline=None)
@given(jobs=workloads, max_wait=st.integers(0, 60), provision=st.integers(0, 10))
def test_a_limit_nobody_reaches_changes_nothing(policy, jobs, max_wait, provision):
    free, roomy = (simulate(jobs, CAP, policy, Overflow(max_wait, provision, most)) for most in (None, 10_000))
    assert (free.starts, free.cloud, free.ends) == (roomy.starts, roomy.cloud, roomy.ends)


def test_a_job_without_room_in_the_cloud_waits_for_whichever_comes_first():
    # Pool of 1, busy until 100. Cloud holds 1 GPU. The second job leaves at 5 and is done at 25.
    jobs = [Job(0, 100, 1), Job(0, 20, 1), Job(1, 20, 1)]
    r = simulate(jobs, 1, "fcfs", Overflow(5, 0, 1))
    assert r.cloud == (False, True, True) and r.starts == (0, 5, 25)
    r = simulate([Job(0, 10, 1), *jobs[1:]], 1, "fcfs", Overflow(5, 0, 1))
    assert r.cloud == (False, True, False) and r.starts == (0, 5, 10)     # the pool was free first


def test_cloud_speed_changes_only_the_runtime_in_the_cloud():
    r = simulate([Job(0, 10, 1), Job(0, 10, 1)], 1, "fcfs", Overflow(0, 0, None, 2))
    assert r.runtimes == [10, 5] and r.ends == [10, 5]


def test_a_job_that_fits_nowhere_is_an_error():
    with pytest.raises(ValueError, match="cloud limit is 6"):
        simulate([Job(0, 1, 9)], 8, "fcfs", Overflow(0, 0, 6))


@pytest.mark.parametrize("bad", [dict(capacity=0), dict(capacity=1.5), dict(speed=0), dict(speed=float("nan"))])
def test_bad_cloud_limits_are_rejected(bad):
    with pytest.raises(ValueError):
        Overflow(0, 0, **bad)
