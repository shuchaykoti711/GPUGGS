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
from collections import OrderedDict, deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import chain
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
# Rules that start whichever waiting job fits and has the lowest number here. Add one as in examples/new_rule.py.
RANKS: dict[str, Callable[[Job], float]] = {"sjf_oracle": lambda job: job.runtime}


@dataclass(frozen=True, slots=True)
class Overflow:
    """Send a job to cloud once it has waited max_wait seconds.

    With capacity, a job that finds no room stays in line. It may still start locally, and it is tried again,
    oldest first, whenever cloud GPUs come back. A job holds its cloud GPUs from the moment it leaves the queue.
    """
    max_wait: float
    provision: float = 600       # seconds from leaving the queue to starting in the cloud
    capacity: int | None = None  # most cloud GPUs in use at once. None is unlimited
    speed: float = 1             # cloud runtime is the local runtime divided by this

    def __post_init__(self) -> None:
        if not (isfinite(self.max_wait) and isfinite(self.provision) and self.max_wait >= 0 and self.provision >= 0):
            raise ValueError("max_wait and provision must be finite and not negative")
        if self.capacity is not None and (self.capacity < 1 or int(self.capacity) != self.capacity):
            raise ValueError("the cloud limit must be a positive whole number of GPUs")
        if not (isfinite(self.speed) and self.speed > 0):
            raise ValueError("cloud speed must be above 0")


@dataclass(frozen=True, slots=True)
class Result:
    jobs: tuple[Job, ...]
    starts: tuple[float, ...]  # same order as jobs
    gpus: int
    policy: Policy
    cloud: tuple[bool, ...]    # True where the job ran in the cloud
    cloud_speed: float = 1

    @property
    def runtimes(self) -> list[float]:
        """How long each job really ran, where it ran."""
        if self.cloud_speed == 1:
            return [j.runtime for j in self.jobs]
        return [j.runtime / self.cloud_speed if c else j.runtime for j, c in zip(self.jobs, self.cloud)]

    @property
    def waits(self) -> list[float]:
        return [s - j.submit for s, j in zip(self.starts, self.jobs)]

    @property
    def ends(self) -> list[float]:
        return [s + r for s, r in zip(self.starts, self.runtimes)]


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
    room = None if overflow is None or overflow.capacity is None else _Room(jobs, gpus, overflow, cloud)
    if overflow is not None and room is None:
        cloud = [j.gpus > gpus for j in jobs]
        order = [i for i in order if not cloud[i]]
    limit = None if overflow is None else overflow.max_wait
    if policy in RANKS:
        starts = _run_ranked(jobs, order, gpus, RANKS[policy], limit, cloud, room)
    else:
        believed = [j.runtime if policy == "easy_oracle" else j.estimate for j in jobs]
        starts = _run_in_order(jobs, order, gpus, None if policy == "fcfs" else believed, limit, cloud, room)
    if room is not None:
        for i, left in room.left.items():
            starts[i] = left + overflow.provision
    elif overflow is not None:
        for i, job in enumerate(jobs):
            if cloud[i]:
                starts[i] = job.submit + (limit if job.gpus <= gpus else 0) + overflow.provision
    return Result(jobs, tuple(starts), gpus, POLICIES[policy], tuple(cloud), 1 if overflow is None else overflow.speed)


class _Room:
    """Cloud GPUs when there is a limit on them."""

    def __init__(self, jobs, pool, overflow, cloud):
        self.jobs, self.pool, self.rule, self.cloud = jobs, pool, overflow, cloud
        self.free = overflow.capacity
        self.back: list[tuple[float, int]] = []   # heap of (time, GPUs) given back
        # Jobs in line, oldest first: too large for the pool, still within the limit, and past it.
        self.only, self.line, self.late = OrderedDict(), OrderedDict(), OrderedDict()
        self.left: dict[int, float] = {}          # job -> when it left for the cloud
        for i, job in enumerate(jobs):
            if job.gpus > max(pool, overflow.capacity):
                raise ValueError(f"job {i} needs {job.gpus} GPUs but the pool has {pool} and the cloud limit is {overflow.capacity}")

    def arrive(self, i):
        (self.only if self.jobs[i].gpus > self.pool else self.line).__setitem__(i, None)

    def started(self, i):
        self.line.pop(i, None)
        self.late.pop(i, None)

    def next(self):
        """The next moment something could leave: cloud GPUs come back, or a job reaches its limit."""
        due = self.jobs[next(iter(self.line))].submit + self.rule.max_wait if self.line else inf
        return min(due, self.back[0][0]) if self.back and (self.late or self.only) else due

    def send(self, now):
        """The jobs that leave now, oldest first."""
        came_back = False
        while self.back and self.back[0][0] <= now:
            self.free += heappop(self.back)[1]
            came_back = True
        due = []
        while self.line and self.jobs[i := next(iter(self.line))].submit + self.rule.max_wait <= now:
            del self.line[i]
            self.late[i] = None
            due.append(i)
        # A job refused earlier stays refused until cloud GPUs come back, so otherwise only new ones need checking.
        gone = []
        for i in chain(self.only, self.late if came_back else due):
            if self.free == 0:
                break
            job = self.jobs[i]
            if job.gpus <= self.free:
                self.free -= job.gpus
                heappush(self.back, (now + self.rule.provision + job.runtime / self.rule.speed, job.gpus))
                self.left[i], self.cloud[i] = now, True
                gone.append(i)
        for i in gone:
            self.only.pop(i, None)
            self.late.pop(i, None)
        return gone


def _run_in_order(jobs, order, capacity, believed, limit, cloud, room=None):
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
        if room:
            room.started(i)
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

    while nxt < total or queue or (room and room.only):
        now = jobs[order[nxt]].submit if nxt < total else inf
        if finishing and finishing[0][0] < now:
            now = finishing[0][0]
        if room:
            now = min(now, room.next())
        elif limit is not None and queue and jobs[queue[0]].submit + limit < now:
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
            i = order[nxt]
            if room:
                room.arrive(i)
            if room is None or jobs[i].gpus <= capacity:
                queue.append(i)
            nxt += 1

        run_policy(now, first_new, released)
        if room:
            gone = room.send(now)
            for i in gone:
                if jobs[i].gpus <= capacity:
                    queue.remove(i)
            if gone:
                run_policy(now, 0, True)
        elif limit is not None and queue and jobs[queue[0]].submit + limit <= now:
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


def _run_ranked(jobs, order, capacity, rank, limit, cloud, room=None):
    starts = [0.0] * len(jobs)
    finishing: list[tuple[float, int]] = []
    queue: list[tuple[float, int, int]] = []  # sorted by (rank, arrival)
    free, nxt, total = capacity, 0, len(order)
    while nxt < total or queue or (room and room.only):
        now = jobs[order[nxt]].submit if nxt < total else inf
        if finishing and finishing[0][0] < now:
            now = finishing[0][0]
        if room:
            now = min(now, room.next())
        elif limit is not None and queue:
            now = min(now, min(jobs[i].submit for _, _, i in queue) + limit)
        while finishing and finishing[0][0] <= now:
            free += jobs[heappop(finishing)[1]].gpus
        while nxt < total and jobs[order[nxt]].submit <= now:
            i = order[nxt]
            if room:
                room.arrive(i)
            if jobs[i].gpus <= capacity:
                insort(queue, (rank(jobs[i]), nxt, i))
            nxt += 1
        k = 0
        while free and k < len(queue):   # starting a job never makes a skipped one fit
            i = queue[k][2]
            if jobs[i].gpus <= free:
                del queue[k]
                starts[i] = now
                free -= jobs[i].gpus
                heappush(finishing, (now + jobs[i].runtime, i))
                if room:
                    room.started(i)
            else:
                k += 1
        if room:
            if room.send(now):
                queue = [e for e in queue if not cloud[e[2]]]
        elif limit is not None:          # leaving frees no GPUs, so nothing else can start
            for entry in [e for e in queue if jobs[e[2]].submit + limit <= now]:
                queue.remove(entry)
                cloud[entry[2]] = True
    return starts
