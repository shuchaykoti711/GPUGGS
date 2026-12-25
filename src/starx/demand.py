"""Future workloads: replicates, nested demand scaling, and faster code."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from random import Random

from .job import Job

HOUR = 3600
WEEK = 7 * 24 * HOUR
SHIFT = 12 * HOUR     # copies move by up to this much either way
MIN_WEEKS = 4


def scale(jobs: Sequence[Job], demand: float, seed: int | str, horizon: float) -> list[Job]:
    """Imported demand: jobs at `demand` times the base. Higher demand always contains lower demand.

    Each job has one uniform number u. Copy k is kept when k + u < demand; copy 0 is the
    job itself. A copy pushed outside [0, horizon) wraps around, so no load is lost at the edges.
    """
    if demand < 0:
        raise ValueError("demand cannot be negative")
    rng = Random(f"keep:{seed}")
    keep = [rng.random() for _ in jobs]
    out, k = [], 0
    while k < demand:
        moves = Random(f"copy:{seed}:{k}")
        for job, u in zip(jobs, keep):
            move = moves.uniform(-SHIFT, SHIFT) if k else 0   # drawn for every job, so demand cannot change it
            if k + u < demand:
                out.append(replace(job, submit=(job.submit + move) % horizon) if k else job)
        k += 1
    return out


def layered(layer: Callable[[int], Sequence[Job]], demand: float, seed: int | str) -> list[Job]:
    """Synthetic demand: layer(0) is the base workload, layer(1), layer(2), ... are independent ones like it.

    Same keep rule and nesting as `scale`, but added jobs are new draws. Copies of the same long job
    hours apart would make bursts, and waits, larger than growth in independent jobs does.
    """
    if demand < 0:
        raise ValueError("demand cannot be negative")
    out, k = [], 0
    while k < demand:
        rng = Random(f"keep:{seed}:{k}")
        out += [job for job in layer(k) if k + rng.random() < demand]
        k += 1
    return out


def speed_up(jobs: Sequence[Job], factor: float, share: float, seed: int | str) -> list[Job]:
    """Divide runtime and estimate by factor for a fixed random share of jobs."""
    rng = Random(f"faster:{seed}")
    return [replace(j, runtime=j.runtime / factor, estimate=None if j.estimate is None else j.estimate / factor)
            if rng.random() < share else j for j in jobs]


def full_weeks(first: float, last: float) -> int:
    return int((last - first) // WEEK)


def bootstrap_weeks(jobs: Sequence[Job], origin: float, weeks: int, rng: Random, horizon: float) -> list[Job]:
    """Fill [0, horizon) with whole recorded weeks drawn with replacement."""
    if weeks < 1:
        raise ValueError("need at least one full week")
    by_week: list[list[Job]] = [[] for _ in range(weeks)]
    for job in sorted(jobs, key=lambda j: j.submit):
        w = int((job.submit - origin) // WEEK)
        if 0 <= w < weeks:
            by_week[w].append(job)
    out, slot = [], 0
    while slot * WEEK < horizon:
        w = rng.randrange(weeks)
        shift = slot * WEEK - (origin + w * WEEK)
        out += [replace(j, submit=j.submit + shift) for j in by_week[w] if j.submit + shift < horizon]
        slot += 1
    return out
