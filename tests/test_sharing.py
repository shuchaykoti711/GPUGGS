"""Pairs checked by hand, the engine without sharing, and a slow second version of the replay."""
from random import Random

import pytest

from gpuggs import Job, simulate
from gpuggs.sharing import can_share, fits, replay_shared


def test_the_rule_by_hand():
    """An 80 GB GPU at 90% has room for 72 GB."""
    assert fits(30, 40, 80) and not fits(40, 40, 80) and fits(36, 36, 80)
    assert can_share([30, 40, 75, None], 80) == [True, True, False, False]
    assert can_share([40, 40], 80) == [False, False] and can_share([40, 40], 80, 1) == [True, True]
    assert can_share([10], 80) == [False] and can_share([], 80) == []        # nobody to share with


def test_two_that_fit_run_together_and_two_that_do_not_take_turns():
    jobs = [Job(0, 10, 1, 10), Job(0, 10, 1, 10)]
    assert replay_shared(jobs, 1, [30, 40], 80) == [0, 0]
    assert replay_shared(jobs, 1, [40, 40], 80) == [0, 10]
    assert replay_shared(jobs, 1, [40, 40], 100) == [0, 0]


def make(rng, share):
    gpus, jobs, peaks = rng.choice((1, 2, 4)), [], []
    for _ in range(rng.randint(1, 16)):
        run, n = rng.randint(1, 20), rng.randint(1, gpus) if rng.random() < .5 else 1
        jobs.append(Job(rng.randint(0, 25), run, n, max(1, run + rng.randint(-6, 9))))
        peaks.append(rng.randint(1, 75) if n == 1 and rng.random() < share else None)
    return gpus, jobs, peaks


@pytest.mark.parametrize("policy", ["easy", "fcfs"])
def test_without_sharing_it_is_the_engine(policy):
    rng = Random(policy)
    for _ in range(300):
        gpus, jobs, peaks = make(rng, 0)
        assert replay_shared(jobs, gpus, peaks, 80, .9, policy) == list(simulate(jobs, gpus, policy).starts)


def slow(jobs, gpus, peaks, policy):
    """Step through every moment. Keep a list of GPUs with names on them, and before each start ask whether the first
    job in line could still begin when it was going to."""
    n, starts, seats = len(jobs), {}, {}
    line_order = sorted(range(n), key=lambda i: (jobs[i].submit, i))

    def seat(i, held):
        """The GPUs job i would take. held maps each GPU to the jobs on it."""
        if peaks[i] is not None:
            alone = [g for g in range(gpus) if len(held[g]) == 1 and peaks[held[g][0]] is not None]
            half = [g for g in alone if peaks[held[g][0]] + peaks[i] <= 72]
            if half:
                return [min(half, key=lambda g: (-peaks[held[g][0]], held[g][0]))]
        empty = [g for g in range(gpus) if not held[g]]
        return empty[:jobs[i].gpus] if len(empty) >= jobs[i].gpus else None

    def at(t, held, sure):
        """Who is still there at t by the estimates. Jobs in sure stay."""
        return [[i for i in x if starts[i] + jobs[i].estimate > t or i in sure] for x in held]

    t = 0
    while len(starts) < n:
        held = [[i for i in starts if g in seats[i] and starts[i] + jobs[i].runtime > t] for g in range(gpus)]
        while True:
            line = [i for i in line_order if i not in starts and jobs[i].submit <= t]
            if not line:
                break
            head, pick = line[0], None
            if seat(head, held):
                pick = head
            elif policy == "easy":
                marks = sorted({starts[i] + jobs[i].estimate for x in held for i in x})
                when = next(m for m in marks if seat(head, at(m, held, ())))
                for i in line[1:]:
                    s = seat(i, held)
                    if not s:
                        continue
                    starts[i], seats[i] = t, s
                    then = [x + [i] if g in s else x for g, x in enumerate(held)]
                    stays = (i,) if t + jobs[i].estimate > max(when, t) else ()
                    after = [[k for k in x if k != i or stays] for x in at(when, then, stays)]
                    good = seat(head, after)
                    del starts[i], seats[i]
                    if good:
                        pick = i
                        break
            if pick is None:
                break
            starts[pick], seats[pick] = t, seat(pick, held)
            for g in seats[pick]:
                held[g].append(pick)
        t += 1
    return [starts[i] for i in range(n)]


@pytest.mark.parametrize("policy", ["easy", "fcfs"])
@pytest.mark.parametrize("seed", range(4))
def test_matches_a_slow_second_version(policy, seed):
    rng = Random(f"{policy} {seed}")
    for _ in range(100):
        gpus, jobs, peaks = make(rng, .8)
        assert replay_shared(jobs, gpus, peaks, 80, .9, policy) == slow(jobs, gpus, peaks, policy), (gpus, jobs, peaks)


def test_what_it_refuses():
    with pytest.raises(ValueError, match="needs 2 GPUs"):
        replay_shared([Job(0, 1, 2, 1)], 1, [None], 80)
    with pytest.raises(ValueError, match="shares one"):
        replay_shared([Job(0, 1, 2, 1)], 2, [5], 80)
    with pytest.raises(ValueError, match="no estimate"):
        replay_shared([Job(0, 1, 1)], 1, [5], 80)
