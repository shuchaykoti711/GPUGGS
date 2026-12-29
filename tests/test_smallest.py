"""Smallest jobs first against schedules worked out by hand and a slow second version."""
from random import Random

import pytest

from gpuggs import Job, simulate
from gpuggs.smallest import smallest_first


def slow(jobs, gpus, patience, known, oldest):
    """The rule written as plainly as possible: at every arrival and end, sort everyone and look at everyone."""
    think = lambda j: j.runtime if known else j.estimate
    starts, t = {}, 0.0
    while len(starts) < len(jobs):
        times = {j.submit for j in jobs} | {starts[i] + jobs[i].runtime for i in starts}
        for t in sorted(times):
            running = [i for i in starts if starts[i] <= t < starts[i] + jobs[i].runtime]
            waiting = [i for i, j in enumerate(jobs) if i not in starts and j.submit <= t]
            if not waiting or any(starts[i] > t for i in starts):
                continue
            size = lambda i: (jobs[i].gpus * think(jobs[i]), jobs[i].submit, i)
            age = lambda i: (jobs[i].submit, i)
            is_late = lambda i: patience is not None and t - jobs[i].submit > patience
            rank = lambda i: (0, *age(i)) if is_late(i) else (1, *size(i))
            before = len(starts)
            line = sorted(waiting, key=age if oldest else rank)
            free = gpus - sum(jobs[i].gpus for i in running)
            while line and jobs[line[0]].gpus <= free:
                i = line.pop(0)
                starts[i] = t
                running.append(i)
                free -= jobs[i].gpus
            if line and free:
                head, back = line[0], sorted(((max(starts[i] + think(jobs[i]), t)), jobs[i].gpus) for i in running)
                have = free
                for end, _ in back:
                    have = free + sum(g for e, g in back if e <= end)
                    if have >= jobs[head].gpus:
                        break
                spare = have - jobs[head].gpus
                for i in sorted(line[1:], key=size if oldest else rank):
                    g, fits = jobs[i].gpus, t + think(jobs[i]) <= end
                    if g <= free and (fits or g <= spare):
                        starts[i] = t
                        free -= g
                        spare -= 0 if fits else g
            if len(starts) > before:
                break
    return tuple(starts[i] for i in range(len(jobs)))


@pytest.mark.parametrize("known, oldest", [(False, False), (True, False), (False, True)])
@pytest.mark.parametrize("patience", [None, 30])
def test_matches_a_slow_second_version(patience, known, oldest):
    rng = Random(f"{patience} {known} {oldest}")
    for _ in range(60):
        gpus = rng.choice((2, 4, 8))
        jobs = []
        for _ in range(rng.randint(1, 22)):
            run = rng.randint(1, 25)
            jobs.append(Job(rng.randint(0, 40), run, rng.randint(1, gpus), estimate=max(1, run + rng.randint(-8, 12))))
        got = smallest_first(jobs, gpus, patience, known=known, reserve_oldest=oldest)
        assert got.starts == slow(jobs, gpus, patience, known, oldest)


def test_by_hand():
    # Four GPUs busy until 10. Then the 1x2 job, the 2x3 job and the 4x5 job, whatever order they came in.
    jobs = [Job(0, 10, 4, estimate=10), Job(1, 5, 4, estimate=5), Job(2, 3, 2, estimate=3), Job(3, 2, 1, estimate=2)]
    assert smallest_first(jobs, 4, None).starts == (0, 13, 10, 10)
    assert simulate(jobs, 4, "easy").starts == (0, 10, 15, 15)
    assert smallest_first(jobs, 4, 8).starts == (0, 10, 15, 15)        # at 10 the big job has waited 9, so it goes first


def test_a_job_past_the_limit_goes_first_so_nobody_waits_forever():
    stream = [Job(t, 10, 1, estimate=10) for t in range(0, 400, 5)]
    big = Job(1, 10, 2, estimate=10)
    waits = lambda patience: smallest_first([*stream, big], 2, patience).waits[-1]
    assert waits(None) > 300 and waits(50) <= 70


def test_what_it_needs_to_know():
    with pytest.raises(ValueError, match="no estimate"):
        smallest_first([Job(0, 1, 1)], 1)
    with pytest.raises(ValueError, match="needs 2 GPUs"):
        smallest_first([Job(0, 1, 2, estimate=1)], 1)
    assert smallest_first([Job(0, 1, 1)], 1, known=True).policy.information == "hindsight"
