"""Discrete-event simulation of one pool of identical GPUs.

State changes only when a job arrives or finishes, so the clock jumps from one
such moment to the next. At each moment, in this order:

1. finished jobs return their GPUs,
2. newly submitted jobs join the queue,
3. the policy starts whatever it may,
4. with cloud overflow, jobs that have waited long enough leave the queue. If the
   oldest job left, the policy runs once more for the new one.

Jobs hold all their GPUs from start to finish (gang scheduling, no preemption).
See docs/engine.md for a worked example and the reasoning behind each rule.
"""
from __future__ import annotations

from bisect import insort
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from heapq import heappop, heappush
from math import inf, isfinite

from .job import Job


@dataclass(frozen=True, slots=True)
class Policy:
    name: str
    information: str  # "submission": usable on a real cluster. "hindsight": needs true runtimes.
    description: str


POLICIES = {p.name: p for p in (
    Policy("fcfs", "submission", "Strict arrival order. The oldest job blocks everyone behind it."),
    Policy("easy", "submission", "Backfill around a reservation for the oldest job, using Job.estimate."),
    Policy("easy_oracle", "hindsight", "The same backfill rule, given true runtimes."),
    Policy("sjf_oracle", "hindsight", "Shortest true runtime among jobs that fit. Can starve large jobs."),
)}


@dataclass(frozen=True, slots=True)
class Overflow:
    """Send a job to cloud once it has waited max_wait seconds. Cloud capacity is unlimited."""
    max_wait: float
    provision: float = 600  # seconds from leaving the queue to starting in the cloud

    def __post_init__(self) -> None:
        if not (isfinite(self.max_wait) and isfinite(self.provision) and self.max_wait >= 0 and self.provision >= 0):
            raise ValueError("max_wait and provision must be finite and not negative")


@dataclass(frozen=True, slots=True)
class Result:
    jobs: tuple[Job, ...]
    starts: tuple[float, ...]  # same order as jobs
    gpus: int
    policy: Policy
    cloud: tuple[bool, ...]    # True where the job ran in the cloud

    @property
    def waits(self) -> list[float]:
        return [s - j.submit for s, j in zip(self.starts, self.jobs)]

    @property
    def ends(self) -> list[float]:
        return [s + j.runtime for s, j in zip(self.starts, self.jobs)]


def simulate(jobs: Sequence[Job], gpus: int, policy: str = "fcfs", overflow: Overflow | None = None) -> Result:
    """Run every job to completion. Equal submit times keep their input order."""
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}; choose from {', '.join(POLICIES)}")
    if gpus < 1:
        raise ValueError("gpus must be at least 1")
    jobs = tuple(jobs)
    for i, job in enumerate(jobs):
        if job.gpus > gpus and overflow is None:
            raise ValueError(f"job {i} needs {job.gpus} GPUs but the pool has {gpus}")
        if policy == "easy" and job.estimate is None:
            raise ValueError(f"job {i} has no estimate; 'easy' may not look at true runtimes")
    order = sorted(range(len(jobs)), key=lambda i: jobs[i].submit)  # stable sort
    cloud = [False] * len(jobs)
    if overflow is not None:
        cloud = [j.gpus > gpus for j in jobs]
        order = [i for i in order if not cloud[i]]
    limit = None if overflow is None else overflow.max_wait
    if policy == "sjf_oracle":
        starts = _run_sjf(jobs, order, gpus, limit, cloud)
    else:
        believed = [j.runtime if policy == "easy_oracle" else j.estimate for j in jobs]
        starts = _run_in_order(jobs, order, gpus, None if policy == "fcfs" else believed, limit, cloud)
    if overflow is not None:
        for i, job in enumerate(jobs):
            if cloud[i]:
                starts[i] = job.submit + (limit if job.gpus <= gpus else 0) + overflow.provision
    return Result(jobs, tuple(starts), gpus, POLICIES[policy], tuple(cloud))


def _run_in_order(jobs, order, capacity, believed, limit, cloud):
    """FCFS when believed is None, otherwise EASY backfill using those runtimes.

    The queue is in submission order, so the jobs that overflow are always at its front.
    """
    starts = [0.0] * len(jobs)
    finishing: list[tuple[float, int]] = []   # heap of (true end, job): drives the clock
    expected: list[tuple[float, int]] = []    # sorted (believed end, job): drives reservations
    queue: deque[int] = deque()
    free, nxt, total = capacity, 0, len(order)

    def start(i, now):
        nonlocal free
        starts[i] = now
        free -= jobs[i].gpus
        heappush(finishing, (now + jobs[i].runtime, i))
        if believed is not None:
            insort(expected, (now + believed[i], i))

    def run_policy(now, first_new, recheck):
        """Start what may start now. recheck means refused jobs could fit after all."""
        head_moved = False
        while queue and jobs[queue[0]].gpus <= free:
            start(queue.popleft(), now)
            head_moved = True
        if believed is None or not queue or free == 0:
            return
        # A job refused earlier stays refused until GPUs are released: time only moves
        # closer to the reservation, and free and spare GPUs only shrink. So when nothing
        # was released and the head is unchanged, only new arrivals need checking.
        begin = 1 if recheck or head_moved else max(1, first_new)
        if begin < len(queue):
            _backfill(jobs, queue, begin, expected, believed, free, now, start)

    while nxt < total or queue:
        now = jobs[order[nxt]].submit if nxt < total else inf
        if finishing and finishing[0][0] < now:
            now = finishing[0][0]
        if limit is not None and queue and jobs[queue[0]].submit + limit < now:
            now = jobs[queue[0]].submit + limit

        released = False
        while finishing and finishing[0][0] <= now:
            _, i = heappop(finishing)
            free += jobs[i].gpus
            released = True
            if believed is not None:
                expected.remove((starts[i] + believed[i], i))
        first_new = len(queue)
        while nxt < total and jobs[order[nxt]].submit <= now:
            queue.append(order[nxt])
            nxt += 1

        run_policy(now, first_new, released)
        if limit is not None and queue and jobs[queue[0]].submit + limit <= now:
            while queue and jobs[queue[0]].submit + limit <= now:
                cloud[queue.popleft()] = True
            run_policy(now, 0, True)
    return starts


def _reservation(jobs, head, expected, free, now):
    """When the head job is expected to start, and how many GPUs it will leave unused then."""
    need, available, crossing = jobs[head].gpus, free, None
    for end, i in expected:
        if crossing is not None and end > crossing:
            break
        available += jobs[i].gpus
        if crossing is None and available >= need:
            crossing = end   # keep counting other jobs expected to end at this same moment
    # A job that outlived its estimate is expected to end any moment, never in the past.
    return max(crossing, now), available - need


def _backfill(jobs, queue, begin, expected, believed, free, now, start):
    shadow, spare = _reservation(jobs, queue[0], expected, free, now)
    kept = [queue.pop() for _ in range(len(queue) - begin)]  # newest first
    kept.reverse()
    for pos, i in enumerate(kept):
        g = jobs[i].gpus
        done_in_time = now + believed[i] <= shadow
        if g <= free and (done_in_time or g <= spare):
            start(i, now)
            free -= g
            if not done_in_time:
                spare -= g
            if free == 0:
                queue.extend(kept[pos + 1:])
                return
        else:
            queue.append(i)


def _run_sjf(jobs, order, capacity, limit, cloud):
    starts = [0.0] * len(jobs)
    finishing: list[tuple[float, int]] = []
    queue: list[tuple[float, int, int]] = []  # sorted by (runtime, arrival rank)
    free, nxt, total = capacity, 0, len(order)
    while nxt < total or queue:
        now = jobs[order[nxt]].submit if nxt < total else inf
        if finishing and finishing[0][0] < now:
            now = finishing[0][0]
        if limit is not None and queue:
            now = min(now, min(jobs[i].submit for _, _, i in queue) + limit)
        while finishing and finishing[0][0] <= now:
            free += jobs[heappop(finishing)[1]].gpus
        while nxt < total and jobs[order[nxt]].submit <= now:
            i = order[nxt]
            insort(queue, (jobs[i].runtime, nxt, i))
            nxt += 1
        k = 0
        while free and k < len(queue):   # starting a job never makes a skipped one fit
            i = queue[k][2]
            if jobs[i].gpus <= free:
                del queue[k]
                starts[i] = now
                free -= jobs[i].gpus
                heappush(finishing, (now + jobs[i].runtime, i))
            else:
                k += 1
        if limit is not None:            # leaving frees no GPUs, so nothing else can start
            for entry in [e for e in queue if jobs[e[2]].submit + limit <= now]:
                queue.remove(entry)
                cloud[entry[2]] = True
    return starts
