"""The job record: the only thing the engine knows about a workload."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class Job:
    """One GPU job. Times are in seconds from any common origin.

    runtime   what actually happened. Only hindsight policies may use it to decide.
    estimate  runtime believed at submission (a time limit or a forecast), if known.
    """
    submit: float
    runtime: float
    gpus: int
    estimate: float | None = None
    user: str | None = None

    def __post_init__(self) -> None:
        if not isfinite(self.submit):
            raise ValueError(f"submit must be finite, got {self.submit}")
        if not (isfinite(self.runtime) and self.runtime > 0):
            raise ValueError(f"runtime must be positive, got {self.runtime}")
        if self.gpus < 1 or int(self.gpus) != self.gpus:
            raise ValueError(f"gpus must be a positive whole number, got {self.gpus}")
        if self.estimate is not None and not (isfinite(self.estimate) and self.estimate > 0):
            raise ValueError(f"estimate must be positive, got {self.estimate}")
