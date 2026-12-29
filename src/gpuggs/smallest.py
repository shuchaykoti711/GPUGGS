"""Smallest jobs first, with backfill. Size is the expected run time x GPUs.

The idea is from Carastan-Santos et al., CCGrid 2019 (hal.science/hal-02237895). The first job in line gets a
reservation, as in EASY backfill, and the rest may start if they do not delay it. A job that has waited longer than
patience goes ahead of all others, oldest first, so nobody waits forever. The order is looked at again whenever a job
arrives or ends. engine.py is left as it is.
"""
from __future__ import annotations

from bisect import bisect_left, insort
from collections import deque
from collections.abc import Callable, Sequence
from heapq import heappop, heappush
from math import inf

from .engine import Policy, Result, _reservation
from .job import Job

PATIENCE = 24 * 3600
Size = Callable[[Job, float], float]        # a job and its believed run time


def area(job: Job, believed: float) -> float:
    return job.gpus * believed


def smallest_first(jobs: Sequence[Job], gpus: int, patience: float | None = PATIENCE, *, known: bool = False,
                   size: Size = area, reserve_oldest: bool = False) -> Result:
    """patience in seconds, None for no limit. known uses true run times, which is hindsight.

    With reserve_oldest the oldest job keeps its place and its reservation, and only the backfill goes by size.
    """
    jobs = tuple(jobs)
    for i, job in enumerate(jobs):
        if job.gpus > gpus:
            raise ValueError(f"job {i} needs {job.gpus} GPUs but the pool has {gpus}")
        if not known and job.estimate is None:
            raise ValueError(f"job {i} has no estimate, and its true run time may not be used")
    believed = [j.runtime if known else j.estimate for j in jobs]
    limit = inf if patience is None else patience
    order = sorted(range(len(jobs)), key=lambda i: jobs[i].submit)
    key = {i: (0 if reserve_oldest else size(jobs[i], believed[i]), n) for n, i in enumerate(order)}
    inner = {i: (size(jobs[i], believed[i]), n) for n, i in enumerate(order)} if reserve_oldest else key
    starts: list[float | None] = [None] * len(jobs)
    finishing: list[tuple[float, int]] = []     # heap of (true end, job)
    expected: list[tuple[float, int]] = []      # sorted (believed end, job)
    line: list[tuple[tuple[float, int], int]] = []      # waiting within the limit, sorted by key
    late: deque[int] = deque()                  # past the limit, oldest first
    ages = deque()                              # not yet late, oldest first. May hold jobs that have started
    free, nxt, total, head_before = gpus, 0, len(order), None

    def start(i: int, now: float) -> None:
        nonlocal free
        starts[i] = now
        free -= jobs[i].gpus
        heappush(finishing, (now + jobs[i].runtime, i))
        insort(expected, (now + believed[i], i))

    while nxt < total or line or late:
        now = jobs[order[nxt]].submit if nxt < total else inf
        if finishing:
            now = min(now, finishing[0][0])
        released = False
        while finishing and finishing[0][0] <= now:
            i = heappop(finishing)[1]
            free += jobs[i].gpus
            expected.remove((starts[i] + believed[i], i))
            released = True
        new = []
        while nxt < total and jobs[order[nxt]].submit <= now:
            i = order[nxt]
            insort(line, (key[i], i))
            ages.append(i)
            new.append(i)
            nxt += 1
        while ages and (starts[ages[0]] is not None or now - jobs[ages[0]].submit > limit):
            i = ages.popleft()
            if starts[i] is None:
                del line[bisect_left(line, (key[i], i))]
                late.append(i)

        while (late or line) and jobs[late[0] if late else line[0][1]].gpus <= free:
            start(late.popleft() if late else line.pop(0)[1], now)
        if not (late or line):
            head_before = None
            continue
        head = late[0] if late else line[0][1]
        # Nothing given back and the same head: whoever was refused before is still refused.
        fresh = released or head != head_before
        head_before = head
        if not free:
            continue
        rest = [*late, *(i for _, i in line)] if fresh else [i for i in new if starts[i] is None]
        if reserve_oldest or not fresh:
            rest.sort(key=inner.get)
        if len(rest) <= 1 and rest[:1] in ([], [head]):
            continue
        shadow, spare = _reservation(jobs, head, expected, free, now)
        for i in rest:
            g = jobs[i].gpus
            if i == head or g > free:
                continue
            in_time = now + believed[i] <= shadow
            if in_time or g <= spare:
                start(i, now)
                if not in_time:
                    spare -= g
                if not free:
                    break
        line = [x for x in line if starts[x[1]] is None]
        if late:
            late = deque(i for i in late if starts[i] is None)
    told = Policy("smallest", "hindsight" if known else "submission", "Smallest expected run time x GPUs first, with backfill.")
    return Result(jobs, tuple(starts), gpus, told, (False,) * len(jobs))
