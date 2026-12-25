"""Seeded synthetic workloads with a known offered load."""
from __future__ import annotations

from dataclasses import dataclass
from math import erf, exp, log, sqrt
from random import Random

from .job import Job

HOUR = 3600


@dataclass(frozen=True, slots=True)
class Workload:
    """Poisson arrivals, lognormal runtimes capped at max_runtime, independent GPU counts.

    These are assumptions chosen for transparency, not a fit to any real cluster.
    load is the target before random variation; one short sample can differ a lot.
    """
    gpus: int = 8
    load: float = 0.7
    days: float = 60
    median_runtime: float = 1.2 * HOUR
    sigma: float = 1.8                         # spread of log runtime; 0 makes all runtimes equal
    max_runtime: float = 7 * 24 * HOUR
    gpu_mix: tuple[tuple[int, float], ...] = ((1, .7), (2, .2), (4, .1))
    users: int = 6
    padding: tuple[float, float] = (1.0, 3.0)  # estimate = runtime x uniform(low, high)

    def __post_init__(self) -> None:
        if self.gpus < 1 or self.load <= 0 or self.days <= 0 or self.users < 1:
            raise ValueError("gpus, load, days and users must be positive")
        if self.median_runtime <= 0 or self.sigma < 0 or self.max_runtime < self.median_runtime:
            raise ValueError("need 0 < median_runtime <= max_runtime and sigma >= 0")
        if not self.gpu_mix or any(g < 1 or g > self.gpus or p <= 0 for g, p in self.gpu_mix):
            raise ValueError("gpu_mix needs positive weights and sizes that fit the pool")
        if not 0 < self.padding[0] <= self.padding[1]:
            raise ValueError("padding must be an increasing positive range")

    @property
    def mean_runtime(self) -> float:
        """Exact mean of the capped lognormal, so that load means what it says."""
        if self.sigma == 0:
            return self.median_runtime
        phi = lambda z: .5 * (1 + erf(z / sqrt(2)))
        z = log(self.max_runtime / self.median_runtime) / self.sigma
        return (self.median_runtime * exp(self.sigma ** 2 / 2) * phi(z - self.sigma)
                + self.max_runtime * (1 - phi(z)))

    @property
    def mean_gpus(self) -> float:
        return sum(g * p for g, p in self.gpu_mix) / sum(p for _, p in self.gpu_mix)

    @property
    def arrival_rate(self) -> float:
        return self.load * self.gpus / (self.mean_runtime * self.mean_gpus)


def generate(spec: Workload, seed: int) -> list[Job]:
    """Same spec and seed, same jobs. Times are whole seconds."""
    rng, t, jobs, horizon = Random(seed), 0.0, [], spec.days * 24 * HOUR
    sizes, weights = zip(*spec.gpu_mix)
    while (t := t + rng.expovariate(spec.arrival_rate)) < horizon:
        runtime = min(spec.median_runtime * exp(spec.sigma * rng.gauss(0, 1)), spec.max_runtime)
        runtime = max(1, round(runtime))
        jobs.append(Job(submit=int(t), runtime=runtime, gpus=rng.choices(sizes, weights)[0],
                        estimate=max(1, round(runtime * rng.uniform(*spec.padding))),
                        user=f"u{rng.randrange(spec.users)}"))
    return jobs
