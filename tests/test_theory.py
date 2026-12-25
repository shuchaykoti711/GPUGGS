"""The engine must reproduce exact queueing results it knows nothing about."""
from random import Random

import pytest

from gpuggs import Job, simulate
from gpuggs.theory import erlang_c, mg1_wait, mmc_wait

N, WARM = 200_000, 5_000


def mean_wait(servers, load, draw, seeds=(1, 2, 3)):
    total = 0.0
    for seed in seeds:
        rng, t, jobs = Random(seed), 0.0, []
        for _ in range(N):
            t += rng.expovariate(load * servers)
            jobs.append(Job(t, draw(rng), 1))
        total += sum(simulate(jobs, servers).waits[WARM:]) / (N - WARM)
    return total / len(seeds)


@pytest.mark.parametrize("servers,load", [(1, .5), (4, .7), (8, .85)])
def test_exponential_runtimes_match_erlang_c(servers, load):
    got = mean_wait(servers, load, lambda r: r.expovariate(1))
    assert got == pytest.approx(mmc_wait(servers, load, 1), rel=.03)


def test_constant_runtimes_match_pollaczek_khinchine():
    assert mean_wait(1, .7, lambda r: 1.0) == pytest.approx(mg1_wait(.7, 1, 0), rel=.03)


def test_variable_runtimes_match_pollaczek_khinchine():
    # 90% take 0.5 and 10% take 5.5: mean 1, variance 2.25
    got = mean_wait(1, .6, lambda r: .5 if r.random() < .9 else 5.5)
    assert got == pytest.approx(mg1_wait(.6, 1, 2.25), rel=.03)


def test_formulas_agree_where_they_overlap():
    assert mmc_wait(1, .6, 2) == pytest.approx(mg1_wait(.6, 2, 1))
    assert erlang_c(1, .6) == pytest.approx(.6)


@pytest.mark.parametrize("load", [1.0, 1.2])
def test_no_steady_state_at_or_above_full_load(load):
    with pytest.raises(ValueError):
        mmc_wait(4, load, 1)


def test_littles_law_holds_exactly():
    """Area under the queue-length curve equals total waiting time."""
    rng = Random(9)
    jobs = [Job(rng.randrange(5000), rng.randrange(1, 200), rng.choice([1, 2, 4]), 100) for _ in range(500)]
    for policy in ("fcfs", "easy", "sjf_oracle"):
        r = simulate(jobs, 8, policy)
        steps = sorted([(j.submit, 1) for j in jobs] + [(s, -1) for s in r.starts])
        area, length, last = 0, 0, steps[0][0]
        for t, change in steps:
            area += length * (t - last)
            length, last = length + change, t
        assert area == sum(r.waits)


def test_overloaded_queue_keeps_growing():
    """Above full load, doubling the run length roughly doubles the average wait."""
    def average(n):
        rng, t, jobs = Random(4), 0.0, []
        for _ in range(n):
            t += rng.expovariate(1.2 * 4)
            jobs.append(Job(t, rng.expovariate(1), 1))
        return sum(simulate(jobs, 4).waits) / n
    assert 1.7 < average(40_000) / average(20_000) < 2.3
