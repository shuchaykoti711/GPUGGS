"""Slurm-style order: a score from time waited and recent use, with backfill around the job with the highest score.

Used only by this study, not by the app. Follows slurm.schedmd.com on the multifactor priority plugin, classic fairshare and Fair Tree:
score = age weight x age + fairshare weight x fairshare. Left out: nested account trees, QOS limits, partition weights, job size
weight, limits per user, reservations, preemption, and which machine a job lands on. Slurm also reserves time for many waiting jobs
and starts jobs between backfill rounds. Here only the first job has a reservation, as in engine.py, which is left as it is.
"""
from __future__ import annotations

from bisect import insort
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from heapq import heappop, heappush
from math import exp, inf, log

from gpuggs import Job
from gpuggs.engine import Policy, Result, _reservation

DAY = 86400
CLASSIC, FAIR_TREE = "classic", "fair_tree"


@dataclass(frozen=True, slots=True)
class Priority:
    age_weight: float = 1000
    fairshare_weight: float = 1000
    longest_age: float = 7 * DAY        # Slurm's defaults for both times
    half_life: float = 7 * DAY
    method: str = FAIR_TREE             # Slurm's default since 19.05
    every: float = 300                  # seconds between new scores when nothing else happens
    shares: Mapping[str | None, float] = field(default_factory=dict)       # 1 for anyone not listed

    def __post_init__(self) -> None:
        if self.method not in (CLASSIC, FAIR_TREE):
            raise ValueError(f"method must be {CLASSIC} or {FAIR_TREE}")
        if min(self.age_weight, self.fairshare_weight) < 0 or min(self.longest_age, self.half_life, self.every) <= 0:
            raise ValueError("weights may not be negative, and times must be above 0")
        if any(not x > 0 for x in self.shares.values()):
            raise ValueError("shares must be above 0")


def age(waited: float, longest: float) -> float:
    return min(1.0, waited / longest)


def faded(use: float, seconds: float, half_life: float) -> float:
    return use * 2 ** (-seconds / half_life)


def classic(use: float, share: float) -> float:
    """use and share are parts of all recent use and of all shares."""
    return 2 ** (-use / share)


def fair_tree(use: Mapping[str | None, float], share: Mapping[str | None, float]) -> dict[str | None, float]:
    """One level. The best share / use gets 1, the last 1 / users. Equal ones share the better rank."""
    level = {u: share[u] / use[u] if use[u] > 0 else inf for u in share}
    out, rank, last = {}, len(level), None
    for n, u in enumerate(sorted(level, key=lambda u: -level[u])):
        if level[u] != last:
            rank, last = len(level) - n, level[u]
        out[u] = rank / len(level)
    return out


def score(p: Priority, waited: float, fairshare: float) -> float:
    return p.age_weight * age(waited, p.longest_age) + p.fairshare_weight * fairshare


class Use:
    """GPU-seconds each user has used, fading by half every half-life. Counted while jobs run."""

    def __init__(self, users: Iterable[str | None], p: Priority, past: Mapping[str | None, float] | None = None) -> None:
        self.p, self.rate, self.at = p, dict.fromkeys(users, 0), 0.0
        self.use = {u: float((past or {}).get(u, 0)) for u in self.rate}
        given = {u: p.shares.get(u, 1) for u in self.rate}
        self.share = {u: x / sum(given.values()) for u, x in given.items()}

    def move(self, now: float) -> None:
        if now > self.at:
            k = log(2) / self.p.half_life
            keep = exp(-k * (now - self.at))
            for u, r in self.rate.items():
                self.use[u] = self.use[u] * keep + r * (1 - keep) / k
            self.at = now

    def fairshare(self) -> dict[str | None, float]:
        total = sum(self.use.values()) or 1
        part = {u: x / total for u, x in self.use.items()}
        return fair_tree(part, self.share) if self.p.method == FAIR_TREE else {u: classic(part[u], self.share[u]) for u in part}


def past_use(runs: Iterable[tuple[str | None, int, float, float]], now: float, half_life: float) -> dict[str | None, float]:
    """Faded GPU-seconds at now, from (user, GPUs, start, end) of earlier jobs. The part after now is not counted."""
    k, out = log(2) / half_life, {}
    for user, gpus, a, b in runs:
        b = min(b, now)
        if a < b:
            out[user] = out.get(user, 0) + gpus * (exp(-k * (now - b)) - exp(-k * (now - a))) / k
    return out


def slurm_order(jobs: Sequence[Job], gpus: int, p: Priority, *, since: Sequence[float] | None = None, running: int = 0,
                past: Mapping[str | None, float] | None = None, users: Iterable[str | None] = ()) -> Result:
    """jobs carry the user or account in Job.user.

    since is when each job really joined the line, if that is before its submit time here. The first `running` jobs were
    already running, so they go first whatever their score. past is recent use at the first submit time. users are people with
    a share but no job here.
    """
    jobs = tuple(jobs)
    for i, job in enumerate(jobs):
        if job.gpus > gpus:
            raise ValueError(f"job {i} needs {job.gpus} GPUs but the pool has {gpus}")
        if job.estimate is None:
            raise ValueError(f"job {i} has no estimate, and its true run time may not be used")
    since = since or [j.submit for j in jobs]
    order = sorted(range(len(jobs)), key=lambda i: jobs[i].submit)
    place = {i: n for n, i in enumerate(order)}
    use = Use(dict.fromkeys([*users, *(j.user for j in jobs)]), p, past)
    use.at = jobs[order[0]].submit if jobs else 0.0
    starts: list[float | None] = [None] * len(jobs)
    finishing: list[tuple[float, int]] = []     # heap of (true end, job)
    expected: list[tuple[float, int]] = []      # sorted (believed end, job)
    line: list[int] = []
    free, nxt, total = gpus, 0, len(order)
    tick = inf

    def start(i: int, now: float) -> None:
        nonlocal free
        starts[i] = now
        free -= jobs[i].gpus
        use.rate[jobs[i].user] += jobs[i].gpus
        heappush(finishing, (now + jobs[i].runtime, i))
        insort(expected, (now + jobs[i].estimate, i))

    while nxt < total or line:
        now = min(jobs[order[nxt]].submit if nxt < total else inf, finishing[0][0] if finishing else inf, tick)
        use.move(now)
        while finishing and finishing[0][0] <= now:
            i = heappop(finishing)[1]
            free += jobs[i].gpus
            use.rate[jobs[i].user] -= jobs[i].gpus
            expected.remove((starts[i] + jobs[i].estimate, i))
        while nxt < total and jobs[order[nxt]].submit <= now:
            line.append(order[nxt])
            nxt += 1
        if line and free:
            fair = use.fairshare()
            key = {i: (i >= running, -score(p, now - since[i], fair[jobs[i].user]), place[i]) for i in line}
            line.sort(key=key.get)
            first = 0
            while first < len(line) and jobs[line[first]].gpus <= free:
                start(line[first], now)
                first += 1
            line = line[first:]
            if line and free:
                shadow, spare = _reservation(jobs, line[0], expected, free, now)
                for i in line[1:]:
                    g = jobs[i].gpus
                    in_time = now + jobs[i].estimate <= shadow
                    if g <= free and (in_time or g <= spare):
                        start(i, now)
                        if not in_time:
                            spare -= g
                        if not free:
                            break
                line = [i for i in line if starts[i] is None]
        # With no GPU free nothing can start, so new scores can wait until one is.
        tick = now + p.every if line and free else inf
    told = Policy("slurm", "submission", "Highest age and fairshare score first, with backfill. Experimental.")
    return Result(jobs, tuple(starts), gpus, told, (False,) * len(jobs))
