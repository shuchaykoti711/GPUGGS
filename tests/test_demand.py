from collections import Counter
from random import Random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from gpuggs import Job, Workload, generate
from gpuggs.demand import HOUR, WEEK, bootstrap_weeks, full_weeks, layered, scale, speed_up

SPAN = 100 * HOUR
bases = st.lists(st.builds(Job, submit=st.integers(0, SPAN - 1), runtime=st.integers(1, 9999), gpus=st.integers(1, 4)), max_size=60)


@settings(max_examples=100, deadline=None)
@given(jobs=bases, seed=st.integers(0, 99))
def test_same_demand_returns_the_original_jobs(jobs, seed):
    assert scale(jobs, 1, seed, SPAN) == jobs


@settings(max_examples=200, deadline=None)
@given(jobs=bases, seed=st.integers(0, 99), a=st.floats(0, 4), b=st.floats(0, 4))
def test_higher_demand_contains_lower_demand(jobs, seed, a, b):
    low, high = (Counter(scale(jobs, m, seed, SPAN)) for m in sorted((a, b)))
    assert not low - high


def test_scaling_adds_jobs_in_proportion_and_never_stretches_them():
    jobs = generate(Workload(days=400), 1)
    kinds = {(j.runtime, j.gpus) for j in jobs}
    for m in (.8, 1.25, 2, 2.6):
        got = scale(jobs, m, 3, 400 * 24 * HOUR)
        assert len(got) / len(jobs) == pytest.approx(m, rel=.03)
        assert {(j.runtime, j.gpus) for j in got} <= kinds
        assert all(0 <= j.submit < 400 * 24 * HOUR for j in got)


def test_copies_move_at_most_twelve_hours():
    base = [Job(50 * HOUR, 10, 1, user=str(i)) for i in range(300)]
    moved = Counter(j.user for j in scale(base, 2, 1, SPAN))
    assert set(moved.values()) == {2}
    gaps = [abs(j.submit - 50 * HOUR) for j in scale(base, 2, 1, SPAN)]
    assert max(gaps) <= 12 * HOUR and sum(g > 6 * HOUR for g in gaps) > 100


def test_same_seed_same_result():
    jobs = generate(Workload(days=30), 1)
    end = 30 * 24 * HOUR
    assert scale(jobs, 1.5, 1, end) == scale(jobs, 1.5, 1, end) != scale(jobs, 1.5, 2, end)


def test_speed_up_divides_runtime_and_estimate_for_a_fixed_share():
    jobs = [Job(i, 100, 1, 300) for i in range(4000)]
    all_faster = speed_up(jobs, 2, 1, seed=1)
    assert {(j.runtime, j.estimate) for j in all_faster} == {(50, 150)}
    some = speed_up(jobs, 2, .3, seed=1)
    assert sum(j.runtime == 50 for j in some) / 4000 == pytest.approx(.3, abs=.03)
    more = speed_up(jobs, 2, .6, seed=1)
    assert all(b.runtime == 50 for a, b in zip(some, more) if a.runtime == 50)


def test_weeks_are_drawn_whole():
    jobs = [Job(w * WEEK + 5 * HOUR + k, 10 + w, 1) for w in range(5) for k in range(w + 1)]
    drawn = bootstrap_weeks(jobs, 0, 5, Random(1), 20 * WEEK)
    seen = set()
    for slot in range(20):
        week = [j for j in drawn if slot * WEEK <= j.submit < (slot + 1) * WEEK]
        w = week[0].runtime - 10
        seen.add(w)
        assert [j.submit - slot * WEEK for j in week] == [5 * HOUR + k for k in range(w + 1)]
    assert len(seen) == 5


def test_weeks_stop_at_the_horizon():
    jobs = [Job(d * 24 * HOUR, 10, 1) for d in range(28)]
    assert max(j.submit for j in bootstrap_weeks(jobs, 0, 4, Random(1), 10 * 24 * HOUR)) < 10 * 24 * HOUR


def test_full_weeks_counts_only_complete_ones():
    assert full_weeks(0, 28 * 24 * HOUR) == 4 and full_weeks(0, 28 * 24 * HOUR - 1) == 3


def test_layers_nest_and_the_base_is_untouched():
    draws = [generate(Workload(days=60), k) for k in range(3)]
    at = lambda m: Counter(layered(draws.__getitem__, m, 1))
    assert at(1) == Counter(draws[0])
    levels = [at(m) for m in (.5, .8, 1, 1.25, 2, 2.5)]
    assert all(not low - high for low, high in zip(levels, levels[1:]))
    assert sum(at(2.5).values()) / len(draws[0]) == pytest.approx(2.5, rel=.1)
