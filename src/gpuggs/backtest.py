"""Replay part of a recorded log and compare it with what really happened."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from .engine import simulate
from .job import Job


@dataclass(frozen=True, slots=True)
class Record:
    """A job plus the moment it really started."""
    job: Job
    start: float

    @property
    def end(self) -> float:
        return self.start + self.job.runtime

    @property
    def wait(self) -> float:
        return self.start - self.job.submit


@dataclass(frozen=True, slots=True)
class Backtest:
    """Waits of the same jobs, in the same order. Jobs that cannot fit the pool are in neither list."""
    recorded: list[float]
    simulated: list[float]
    too_large: int          # jobs submitted in the window and left out
    gpus: list[int] = field(default_factory=list)      # what each job asked for


def window_jobs(records: Sequence[Record], begin: float, end: float, gpus: int) -> tuple[list[Job], list[Record], int, int]:
    """Jobs submitted in [begin, end), after the recorded state at begin.

    Jobs already running enter first with their remaining runtime, then jobs already queued. Returns the jobs, the
    record behind each, how many were already there, and how many new ones cannot fit the pool and are left out.
    """
    running, queued, new = [], [], []
    for r in records:
        if r.job.submit >= end:
            continue
        if r.job.submit >= begin:
            new.append(r)
        elif r.start >= begin:
            queued.append(r)
        elif r.end > begin:
            running.append(r)
    there = []
    for r in running:
        done = begin - r.start
        left = None if r.job.estimate is None else max(1, r.job.estimate - done)
        there.append((replace(r.job, submit=begin, runtime=r.job.runtime - done, estimate=left), r))
    there += [(replace(r.job, submit=begin), r) for r in sorted(queued, key=lambda r: r.job.submit)]
    there = [x for x in there if x[0].gpus <= gpus]
    scored = [r for r in new if r.job.gpus <= gpus]
    return [j for j, _ in there] + [r.job for r in scored], [r for _, r in there] + scored, len(there), len(new) - len(scored)


def replay_window(records: Sequence[Record], begin: float, end: float, gpus: int, policy: str) -> Backtest:
    """Simulate jobs submitted in [begin, end), starting from the recorded state at begin.

    Jobs already there are not scored. Arrivals after end are ignored, which slightly flatters policies that let
    later jobs overtake.
    """
    jobs, sources, warm, too_large = window_jobs(records, begin, end, gpus)
    return Backtest([r.wait for r in sources[warm:]], simulate(jobs, gpus, policy).waits[warm:], too_large,
                    [j.gpus for j in jobs[warm:]])


def with_history_estimates(records: Sequence[Record], *, recent: int = 5, default: float = 86400.0) -> list[Record]:
    """Attach the runtime estimate a scheduler could have made at each submission.

    Rule: the longest of the user's last `recent` finished jobs with the same GPU count,
    else with any GPU count, else `default`. Only jobs whose recorded end is at or before
    the submission are used, so nothing from the future leaks in.
    """
    finished = sorted(range(len(records)), key=lambda i: records[i].end)
    ends = [records[i].end for i in finished]
    past: dict[tuple, deque[float]] = defaultdict(lambda: deque(maxlen=recent))
    out: list[Record | None] = [None] * len(records)
    seen = 0
    for i in sorted(range(len(records)), key=lambda i: records[i].job.submit):
        job = records[i].job
        upto = bisect_right(ends, job.submit)
        for k in finished[seen:upto]:
            old = records[k].job
            past[old.user, old.gpus].append(old.runtime)
            past[old.user, None].append(old.runtime)
        seen = max(seen, upto)
        known = past.get((job.user, job.gpus)) or past.get((job.user, None))
        out[i] = replace(records[i], job=replace(job, estimate=max(known) if known else default))
    return out
