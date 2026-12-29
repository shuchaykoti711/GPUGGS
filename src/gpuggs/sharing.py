"""Two jobs on one GPU, only when their peak memory fits together.

fixes.py shares without this when a log has no memory data: it counts halves of GPUs and does not know which two sit
together. Here every pair is checked. Everything else is as in engine.py: strict order, or backfill around a
reservation for the first job in line.
"""
from __future__ import annotations

from bisect import insort
from collections.abc import Sequence
from heapq import heappop, heappush
from math import inf

from .job import Job

FILL = .9           # two jobs may use at most this part of a GPU's memory together


def fits(a: float, b: float, gpu_gb: float, fill: float = FILL) -> bool:
    """Whether two peaks, in GB, fit on one GPU."""
    return a + b <= gpu_gb * fill + 1e-9


def can_share(peaks: Sequence[float | None], gpu_gb: float, fill: float = FILL) -> list[bool]:
    """Which jobs fit beside at least one of the others. None is unknown, and never shares."""
    small = sorted((p, i) for i, p in enumerate(peaks) if p is not None)[:2]
    other = lambda i: next((p for p, k in small if k != i), inf)
    return [p is not None and fits(p, other(i), gpu_gb, fill) for i, p in enumerate(peaks)]


def replay_shared(jobs: Sequence[Job], gpus: int, peaks: Sequence[float | None], gpu_gb: float, fill: float = FILL,
                  policy: str = "easy") -> list[float]:
    """When each job starts. peaks holds a number for the one-GPU jobs that may share, and None for the rest.

    A job that may share joins a GPU with one such job if both fit, the fullest one first, else it takes a free GPU,
    whose other half is then open to another.
    """
    for i, job in enumerate(jobs):
        if job.gpus > gpus or (peaks[i] is not None and job.gpus > 1):
            raise ValueError(f"job {i} needs {job.gpus} GPUs, and {'shares one' if job.gpus <= gpus else f'the pool has {gpus}'}")
        if policy == "easy" and job.estimate is None:
            raise ValueError(f"job {i} has no estimate")
    order = sorted(range(len(jobs)), key=lambda i: jobs[i].submit)
    starts, ends = [0.0] * len(jobs), [0.0] * len(jobs)     # ends are believed, for the reservation
    finishing: list[tuple[float, int]] = []
    whole: list[tuple[float, int]] = []                     # sorted (believed end, job) of the jobs that do not share
    on: dict[int, list[int]] = {}                           # shared GPU, named by the first job on it -> who is there
    where: dict[int, int] = {}
    line: list[int] = []
    free, nxt = gpus, 0
    together = lambda a, b: fits(peaks[a], peaks[b], gpu_gb, fill)

    def host(i: int) -> int | None:
        open_ = [g for g, x in on.items() if len(x) == 1 and together(x[0], i)]
        return max(open_, key=lambda g: (peaks[on[g][0]], -g), default=None)

    def start(i: int, now: float, g: int | None) -> None:
        nonlocal free
        starts[i], ends[i] = now, now + (jobs[i].estimate or 0)
        heappush(finishing, (now + jobs[i].runtime, i))
        if g is not None:
            on[g].append(i)
            where[i] = g
            return
        free -= jobs[i].gpus
        if peaks[i] is None:
            insort(whole, (ends[i], i))
        else:
            on[i], where[i] = [i], i

    def ready(i: int) -> tuple[bool, int | None]:
        g = host(i) if peaks[i] is not None else None
        return g is not None or jobs[i].gpus <= free, g

    def opens(g: int, head: int) -> float:
        """When a shared GPU can take the head: once empty, or for a job that shares, once whoever stays fits beside it."""
        there = sorted(on[g], key=ends.__getitem__)
        if peaks[head] is not None and len(there) == 2 and together(there[1], head):
            return ends[there[0]]
        return ends[there[-1]]

    def backfill(head: int, now: float) -> None:
        back = sorted([(e, jobs[i].gpus) for e, i in whole] + [(opens(g, head), 1) for g in on])
        have, crossing = free, None
        for e, n in back:
            if crossing is not None and e > crossing:
                break
            have += n
            if crossing is None and have >= jobs[head].gpus:
                crossing = e
        shadow, spare = max(crossing, now), have - jobs[head].gpus
        again = True
        while again:            # a job that opens half a GPU may let in one that was refused a moment ago
            again = False
            for i in line[1:]:
                ok, g = ready(i)
                if not ok:
                    continue
                late = now + jobs[i].estimate > shadow
                # Joining a GPU costs the head something only if that GPU was counted on and is no longer open to it.
                costs = late and (jobs[i].gpus if g is None else int(
                    opens(g, head) <= crossing and not (peaks[head] is not None and together(i, head))))
                if costs > spare:
                    continue
                spare -= costs
                line.remove(i)
                start(i, now, g)
                if g is None and peaks[i] is not None:
                    again = True
                    break

    while nxt < len(order) or line:
        now = min(jobs[order[nxt]].submit if nxt < len(order) else inf, finishing[0][0] if finishing else inf)
        while finishing and finishing[0][0] <= now:
            i = heappop(finishing)[1]
            if peaks[i] is None:
                whole.remove((ends[i], i))
                free += jobs[i].gpus
                continue
            g = where.pop(i)
            on[g].remove(i)
            if not on[g]:
                del on[g]
                free += 1
        while nxt < len(order) and jobs[order[nxt]].submit <= now:
            line.append(order[nxt])
            nxt += 1
        while line:
            ok, g = ready(line[0])
            if not ok:
                break
            start(line.pop(0), now, g)
        if policy == "easy" and len(line) > 1 and (free or any(len(x) == 1 for x in on.values())):
            backfill(line[0], now)
    return starts
