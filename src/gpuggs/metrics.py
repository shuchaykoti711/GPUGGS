"""Measurements taken from a finished simulation or a recorded log."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import ceil, exp, log

from .engine import Result
from .job import Job


@dataclass(frozen=True, slots=True)
class Summary:
    jobs: int
    mean_wait: float
    p95_wait: float
    max_wait: float
    share_delayed: float     # share of jobs waiting longer than the threshold
    mean_turnaround: float   # wait plus runtime
    allocation: float        # GPU-time allocated on the pool / available over the makespan


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile: always a value that occurred."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(0, ceil(q * len(ordered)) - 1)]


def summarize(result: Result, *, delayed_after: float = 60.0) -> Summary:
    if not result.jobs:
        raise ValueError("no jobs to summarize")
    waits, n = result.waits, len(result.jobs)
    local = [(j, end) for j, end, cloud in zip(result.jobs, result.ends, result.cloud) if not cloud]
    span = max(end for _, end in local) - min(j.submit for j in result.jobs) if local else 1
    return Summary(n, sum(waits) / n, percentile(waits, .95), max(waits),
                   sum(w > delayed_after for w in waits) / n,
                   sum(w + j.runtime for w, j in zip(waits, result.jobs)) / n,
                   sum(j.gpus * j.runtime for j, _ in local) / (span * result.gpus))


def offered_load(jobs: Iterable[Job], gpus: int, period: float) -> float:
    """GPU-time requested per unit of GPU-time available.

    At 1.0 or above the queue has no steady state: average wait depends on how long
    you simulate, so it must not be reported as a property of the pool.
    """
    if period <= 0 or gpus < 1:
        raise ValueError("period and gpus must be positive")
    return sum(j.gpus * j.runtime for j in jobs) / (gpus * period)


def error_factor(simulated: float, recorded: float, *, unit: float = 60.0) -> float:
    """Symmetric ratio error on 1 + minutes. 1.0 is exact; 2.0 is off by a factor of two."""
    return exp(abs(log((1 + simulated / unit) / (1 + recorded / unit))))


def rounded(x):
    """Four decimals everywhere in a result. Python 3.12 adds floats more exactly than 3.10, so the last digits differ."""
    if isinstance(x, float):
        return round(x, 4)
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return [rounded(v) for v in x] if isinstance(x, (list, tuple)) else x
