"""Why jobs waited, from what a log recorded. No simulation.

Every moment a job waited is one of two kinds: fewer GPUs were free than it asked for, or enough were free and it
still waited. A job is judged alone, so two waiting jobs may count the same free GPUs.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import inf

from .backtest import Record

DELAY = 60                  # seconds. A shorter wait is not counted as waiting
BIG = 4                     # a big job needs at least a quarter of the pool
BIG_JOBS, BIG_GAP = 20, .5  # what it takes to say that people may wait before they submit
Sizes = Sequence[tuple[float, int]]   # (from when, GPUs in the pool), oldest first


@dataclass(frozen=True, slots=True)
class Waiting:
    """Hours are job-hours. The first of each pair is one-GPU jobs, the second is the rest."""
    jobs: tuple[int, int]
    delayed: tuple[int, int]
    waited: tuple[float, float]
    free: tuple[float, float]       # part of waited with enough free GPUs
    big: int                        # jobs that need at least a quarter of the pool
    big_room: float                 # share of the time with room for such a job
    big_at_once: float | None       # share of them that started within DELAY

    @property
    def free_share(self) -> float:
        return sum(self.free) / sum(self.waited) if sum(self.waited) else 0

    @property
    def hidden(self) -> bool:
        """Big jobs start at once far more often than there is room, so people may be waiting before they submit."""
        return self.big >= BIG_JOBS and self.big_at_once - self.big_room >= BIG_GAP


class Pool:
    """GPUs in the pool and GPUs in use, moment by moment."""

    def __init__(self, records: Sequence[Record], sizes: Sizes) -> None:
        change = Counter()
        for r in records:
            change[r.start] += r.job.gpus
            change[r.end] -= r.job.gpus
        starts = [t for t, _ in sizes]
        self.times = sorted({*change, *starts[1:]})
        self.size, self.used, now = [], [], 0
        for t in self.times:
            now += change[t]
            self.used.append(now)
            self.size.append(sizes[max(0, bisect_right(starts, t) - 1)][1])
        self.first = sizes[0][1]
        self._sums: dict[int, list[float]] = {}

    def size_at(self, t: float) -> int:
        i = bisect_right(self.times, t) - 1
        return self.size[i] if i >= 0 else self.first

    def over(self) -> tuple[float, int, int] | None:
        """The first moment with the most GPUs in use beyond the pool: when, in use, in the pool."""
        i = max(range(len(self.times)), key=lambda i: self.used[i] - self.size[i], default=None)
        return None if i is None or self.used[i] <= self.size[i] else (self.times[i], self.used[i], self.size[i])

    def room(self, gpus: int, begin: float, end: float) -> float:
        """Seconds between begin and end with at least this many GPUs free."""
        return self._between(gpus, lambda size: gpus, begin, end)

    def room_for_big(self, begin: float, end: float) -> float:
        return self._between(0, lambda size: -(-size // BIG), begin, end)

    def _between(self, key: int, need: Callable[[int], int], begin: float, end: float) -> float:
        fits = lambda i: self.size[i] - self.used[i] >= need(self.size[i])
        if key not in self._sums:
            sums = [0.0]
            for i in range(len(self.times) - 1):
                sums.append(sums[-1] + (self.times[i + 1] - self.times[i] if fits(i) else 0))
            self._sums[key] = sums
        def until(t):
            i = bisect_right(self.times, t) - 1
            if i < 0:               # before the first job: the pool is empty
                return t - self.times[0] if self.times and self.first >= need(self.first) else 0
            return self._sums[key][i] + (t - self.times[i] if fits(i) else 0)
        return until(end) - until(begin)


def split(records: Sequence[Record], sizes: Sizes, begin: float = -inf, end: float = inf, pool: Pool | None = None) -> Waiting:
    """Split the waits of jobs submitted in [begin, end). records also needs the jobs that were running before."""
    pool = pool or Pool(records, sizes)
    jobs, delayed, waited, free = [0, 0], [0, 0], [0.0, 0.0], [0.0, 0.0]
    big = at_once = 0
    scored = [r for r in records if begin <= r.job.submit < end]
    for r in scored:
        size = pool.size_at(r.job.submit)
        k = r.job.gpus > 1
        jobs[k] += 1
        if r.job.gpus * BIG >= size:
            big += 1
            at_once += r.wait <= DELAY
        if r.wait > DELAY:
            delayed[k] += 1
            waited[k] += r.wait / 3600
            free[k] += pool.room(r.job.gpus, r.job.submit, r.start) / 3600
    if scored:
        begin = max(begin, min(r.job.submit for r in scored)) if begin == -inf else begin
        end = max(r.job.submit for r in scored) if end == inf else end
    room = pool.room_for_big(begin, end) / (end - begin) if scored and end > begin else 0
    return Waiting(tuple(jobs), tuple(delayed), tuple(waited), tuple(free), big, room, at_once / big if big else None)
