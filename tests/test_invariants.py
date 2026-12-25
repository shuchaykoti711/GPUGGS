"""Rules every schedule must obey, checked on thousands of random workloads."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from gpuggs import POLICIES, Job, simulate
from reference import reference

CAP = 8
job = st.builds(Job, submit=st.integers(0, 60), runtime=st.integers(1, 30),
                gpus=st.integers(1, CAP), estimate=st.integers(1, 40))
workloads = st.lists(job, min_size=1, max_size=30)


@pytest.mark.parametrize("policy", POLICIES)
@settings(max_examples=400, deadline=None)
@given(jobs=workloads)
def test_schedule_is_feasible_and_matches_reference(policy, jobs):
    r = simulate(jobs, CAP, policy)
    assert len(r.starts) == len(jobs)
    assert all(w >= 0 for w in r.waits)
    for t in r.starts:   # usage can only peak when something starts
        assert sum(j.gpus for j, s in zip(jobs, r.starts) if s <= t < s + j.runtime) <= CAP
    assert list(r.starts) == reference(jobs, CAP, policy)


@settings(max_examples=400, deadline=None)
@given(jobs=workloads)
def test_fcfs_never_reorders(jobs):
    r = simulate(jobs, CAP, "fcfs")
    ranked = [s for _, s in sorted(enumerate(r.starts), key=lambda p: (jobs[p[0]].submit, p[0]))]
    assert ranked == sorted(ranked)


@settings(max_examples=400, deadline=None)
@given(jobs=workloads)
def test_no_policy_idles_when_the_oldest_job_fits(jobs):
    for policy in ("fcfs", "easy", "easy_oracle"):
        r = simulate(jobs, CAP, policy)
        for t in {*r.ends, *(j.submit for j in jobs)}:
            used = sum(j.gpus for j, s in zip(jobs, r.starts) if s <= t < s + j.runtime)
            waiting = [(j.submit, i) for i, (j, s) in enumerate(zip(jobs, r.starts)) if j.submit <= t < s]
            if waiting:
                assert jobs[min(waiting)[1]].gpus > CAP - used


@settings(max_examples=300, deadline=None)
@given(jobs=workloads, shift=st.integers(-1000, 1000))
def test_shifting_the_clock_changes_nothing(jobs, shift):
    moved = [Job(j.submit + shift, j.runtime, j.gpus, j.estimate) for j in jobs]
    for policy in POLICIES:
        assert simulate(jobs, CAP, policy).waits == simulate(moved, CAP, policy).waits
