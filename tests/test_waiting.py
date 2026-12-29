"""Why jobs waited: small cases worked by hand, and a slow second-by-second count to compare against."""
from random import Random

import pytest

from gpuggs import Job
from gpuggs.backtest import Record
from gpuggs.waiting import Pool, split


def rec(submit, start, runtime, gpus):
    return Record(Job(submit, runtime, gpus), start)


def test_not_enough_free_gpus():
    """4 GPUs. A holds all of them for an hour, so B waits an hour with none free."""
    w = split([rec(0, 0, 3600, 4), rec(0, 3600, 100, 1)], [(0, 4)])
    assert w.waited == (1, 0) and w.free == (0, 0) and w.free_share == 0


def test_enough_free_but_it_still_waited():
    """4 GPUs. A holds 1 for an hour. B wants 2, and 3 are free the whole time."""
    w = split([rec(0, 0, 3600, 1), rec(0, 3600, 100, 2)], [(0, 4)])
    assert w.waited == (0, 1) and w.free == (0, 1) and w.free_share == 1


def test_one_wait_can_be_both():
    """4 GPUs. A holds 3 for 30 minutes. B wants 2 and starts after an hour: 30 minutes short, 30 with enough free."""
    w = split([rec(0, 0, 1800, 3), rec(0, 3600, 100, 2)], [(0, 4)])
    assert w.waited == (0, 1) and w.free == (0, .5)


def test_a_minute_is_not_waiting():
    assert split([rec(0, 60, 100, 1)], [(0, 4)]).waited == (0, 0)
    assert split([rec(0, 61, 100, 1)], [(0, 4)]).waited[0] == pytest.approx(61 / 3600)


def test_jobs_from_before_the_period_hold_their_gpus():
    """A was submitted before the period and is not scored, but its GPUs are taken."""
    w = split([rec(0, 0, 10_000, 4), rec(5000, 10_000, 100, 1)], [(0, 4)], 4000, 20_000)
    assert w.jobs == (1, 0) and w.free == (0, 0) and w.waited[0] == pytest.approx(5000 / 3600)


def test_the_pool_can_change_size():
    """2 GPUs, both taken. After 30 minutes the pool grows to 4, and B still waits 30 minutes more."""
    w = split([rec(0, 0, 7200, 2), rec(0, 3600, 100, 2)], [(0, 2), (1800, 4)])
    assert w.waited == (0, 1) and w.free == (0, .5)


def test_more_in_use_than_the_pool_has():
    rows = [rec(0, 0, 100, 3), rec(0, 50, 100, 3)]
    assert Pool(rows, [(0, 4)]).over() == (50, 6, 4)
    assert Pool(rows, [(0, 6)]).over() is None
    assert Pool([rec(0, 0, 100, 4), rec(0, 100, 100, 4)], [(0, 4)]).over() is None     # one ends as the next starts


def test_people_may_wait_before_they_submit():
    """A pool with room for a big job 10% of the time, where each big job still starts at once."""
    full = [rec(1000 * i, 1000 * i, 900, 4) for i in range(30)]
    big = [rec(1000 * i + 900, 1000 * i + 900, 50, 1) for i in range(30)]
    w = split(full + big, [(0, 4)])
    assert w.big == 60 and w.big_at_once == 1 and w.big_room < .1 and w.hidden
    assert not split((full + big)[:19], [(0, 4)]).hidden       # too few big jobs to say


@pytest.mark.parametrize("seed", range(20))
def test_matches_counting_every_second(seed):
    rng = Random(seed)
    rows = []
    for _ in range(25):
        submit = rng.randrange(2000)
        rows.append(rec(submit, submit + rng.choice([0, 30, rng.randrange(900)]), rng.randrange(1, 800), rng.choice([1, 1, 2, 4])))
    sizes = [(0, 12), (900, 9), (1500, 14)]
    size = lambda t: [g for s, g in sizes if s <= t][-1]
    used = lambda t: sum(r.job.gpus for r in rows if r.start <= t < r.end)
    waited = sum(r.wait for r in rows if r.wait > 60)
    free = sum(size(t) - used(t) >= r.job.gpus for r in rows if r.wait > 60 for t in range(r.job.submit, r.start))
    w = split(rows, sizes)
    assert sum(w.waited) * 3600 == pytest.approx(waited) and sum(w.free) * 3600 == pytest.approx(free)
