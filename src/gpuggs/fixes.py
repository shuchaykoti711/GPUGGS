"""Replay a recorded log with one thing fixed at a time, next to the same log with more GPUs.

The fixes follow "Plenty of Room in the Middle" (arXiv 2610.36329), which measured one cluster and suggested them.
Demand is held fixed, so the gains lean high: people may submit more once waits fall.
"""
from __future__ import annotations

from array import array
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from math import ceil
from random import Random
from statistics import mean, median

from .backtest import Record, window_jobs
from .engine import simulate
from .job import Job
from .sharing import FILL, can_share, replay_shared
from .smallest import smallest_first

IDLE_AFTER = 2 * 3600        # seconds an idle job may run before it is stopped
SMALL = 20                   # percent of compute and of memory below which a job may share
GPU_GB = 80                  # memory of one GPU, assumed when neither the log nor the person says
IDLE_DRAWS, SHARE_DRAWS = 20, 5
GROWTH = (.05, .10)
SLOWER = (1.2, 1.5, 1.7)     # guesses at how much longer a job runs when it shares. Only the first one ranks
SHARE_RANGE, IDLE_RANGE = (.10, .75), (.01, .06)     # low and high guesses, for a log without GPU use
LONGER = 60                  # seconds more than before that count as waiting longer
Usage = tuple[float, float | None]      # percent of compute and of memory a job used


@dataclass(frozen=True, slots=True)
class Window:
    """Jobs submitted in one period, after the ones already there. Only the new ones are changed or counted."""
    jobs: list[Job]
    warm: int                       # how many of the first jobs were already running or queued
    real: list[float]               # recorded waits of the new ones
    gpus: int
    usage: list[Usage | None]       # one for each job, None where unknown
    peaks: list[float | None] | None = None     # GB of GPU memory each job needed at most. None when the log has none at all


@dataclass(frozen=True, slots=True)
class Settings:
    won_back: float = .03           # share of GPU time won back by stopping idle jobs, when use is unknown
    share: float = .5               # share of the one-GPU jobs that may share which do
    slower: float = SLOWER[0]       # how much longer a job runs when it shares
    slowdowns: tuple[float, ...] = ()       # more guesses at that, replayed after the ranking
    patience: float = 24            # hours after which a job goes ahead of the smallest
    gpu_gb: float | None = None     # memory of one GPU. None takes it from the log, or GPU_GB
    fill: float = FILL              # part of it that two jobs may use together
    # Low and high guesses that replace won_back and share when use is unknown. None replays only those two numbers.
    idle_range: tuple[float, float] | None = None
    share_range: tuple[float, float] | None = None


def window(records: Sequence[Record], begin: float, end: float, gpus: int, usage: dict[int, Usage] | None = None,
           peaks: dict[int, float] | None = None) -> Window:
    """usage and peaks are keyed by id(record)."""
    jobs, sources, warm, _ = window_jobs(records, begin, end, gpus)
    return Window(jobs, warm, [r.wait for r in sources[warm:]], gpus, [(usage or {}).get(id(r)) for r in sources],
                  [peaks.get(id(r)) for r in sources] if peaks else None)


def stop_idle(w: Window, target: float, rng: Random) -> tuple[list[Job], float]:
    """Cut idle jobs to two hours. Returns the jobs and the GPU-seconds won back.

    Without usage data the jobs are drawn at random until target, a share of the window's GPU time, is won back.
    """
    jobs, saved = list(w.jobs), 0.0
    new = range(w.warm, len(jobs))
    long = [i for i in new if jobs[i].runtime > IDLE_AFTER]
    known = any(w.usage[w.warm:])
    if known:
        long = [i for i in long if w.usage[i] and w.usage[i][0] <= 0]
    else:
        rng.shuffle(long)
    limit = target * sum(jobs[i].gpus * jobs[i].runtime for i in new)
    for i in long:
        more = jobs[i].gpus * (jobs[i].runtime - IDLE_AFTER)
        if known or saved + more <= limit:
            saved += more
            jobs[i] = replace(jobs[i], runtime=IDLE_AFTER)
    return jobs, saved


def may_share(w: Window, i: int, known: bool | None = None) -> bool:
    """One-GPU jobs. With usage data, only the ones known to use little. Memory is left to fitting() when its peaks are known.

    known says whether the log has usage data. Pass it when asking about many jobs, so it is looked up once.
    """
    if i < w.warm or w.jobs[i].gpus > 1:
        return False
    if not (any(w.usage[w.warm:]) if known is None else known):
        return True
    use = w.usage[i]
    return use is not None and use[0] < SMALL and (w.peaks is not None or (use[1] is not None and use[1] < SMALL))


def fitting(w: Window, gpu_gb: float, fill: float) -> list[bool]:
    """With known peaks: the jobs that may share and fit on one GPU with at least one other of them."""
    known = any(w.usage[w.warm:])
    return can_share([p if may_share(w, i, known) else None for i, p in enumerate(w.peaks)], gpu_gb, fill)


def share_gpus(w: Window, share: float, slower: float, rng: Random) -> tuple[list[Job], float]:
    """Jobs for a pool of twice as many halves. Returns them and the seconds of running that sharing adds."""
    jobs, added, known = [], 0.0, any(w.usage[w.warm:])
    for i, j in enumerate(w.jobs):
        if may_share(w, i, known) and rng.random() < share:
            jobs.append(replace(j, runtime=j.runtime * slower, estimate=j.estimate and j.estimate * slower))
            added += j.runtime * (slower - 1)
        else:
            jobs.append(replace(j, gpus=j.gpus * 2))
    return jobs, added


def share_checked(w: Window, settings: Settings, policy: str, rng: Random) -> tuple[list[float], float]:
    """Share only where peak memory fits. Returns the waits in seconds and the running that sharing adds."""
    jobs, peaks, added = list(w.jobs), [None] * len(w.jobs), 0.0
    for i, ok in enumerate(fitting(w, settings.gpu_gb, settings.fill)):
        if ok and rng.random() < settings.share:
            j = jobs[i]
            jobs[i] = replace(j, runtime=j.runtime * settings.slower, estimate=j.estimate and j.estimate * settings.slower)
            peaks[i] = w.peaks[i]
            added += j.runtime * (settings.slower - 1)
    starts = replay_shared(jobs, w.gpus, peaks, settings.gpu_gb, settings.fill, policy)
    return [s - j.submit for s, j in zip(starts, jobs)], added


def growth(gpus: int, share: float) -> int:
    return max(1, round(gpus * share))


@dataclass(frozen=True, slots=True)
class Payers:
    """Who pays for a new order: jobs that need a quarter of the pool or more, and whoever waited longest. Hours."""
    big: float
    longest: float


def is_big(w: Window, j: Job) -> bool:
    return j.gpus * 4 >= w.gpus


@dataclass(slots=True)
class Hurt:
    """Who waits longer under one draw of a fix. Hours."""
    longer: int = 0             # jobs that wait over a minute more than before
    big: float = 0              # waited by jobs that need a quarter of the pool or more
    stopped: int = 0            # idle jobs that were stopped
    waits: array = field(default_factory=lambda: array("d"))    # until the last period is in
    most: float = 0             # what 95 in 100 jobs waited less than


def under(waits: Sequence[float], share: float = .95) -> float:
    """The wait that this share of the jobs did not go over."""
    return sorted(waits)[max(0, ceil(share * len(waits)) - 1)] if waits else 0


def split_waits(w: Window, got: Sequence[float]) -> tuple[tuple[float, float], Payers]:
    """got is seconds, one for each job of the window."""
    out, big, longest = [0.0, 0.0], 0.0, 0.0
    for x, j in zip(got[w.warm:], w.jobs[w.warm:]):
        out[j.gpus > 1] += x / 3600
        big += x / 3600 if is_big(w, j) else 0
        longest = max(longest, x / 3600)
    return (out[0], out[1]), Payers(big, longest)


def waits(w: Window, jobs: Sequence[Job], gpus: int, policy: str) -> tuple[float, float]:
    """Hours waited by one-GPU jobs and by the rest."""
    out = [0.0, 0.0]
    for x, j in zip(simulate(jobs, gpus, policy).waits[w.warm:], w.jobs[w.warm:]):
        out[j.gpus > 1] += x / 3600
    return out[0], out[1]


class Fixes:
    """Every fix over every window, one simulation at a time."""

    def __init__(self, windows: Sequence[Window], policy: str, settings: Settings, seed: int = 0) -> None:
        self.windows, self.policy, self.seed = windows, policy, seed
        self.settings = settings if settings.gpu_gb else replace(settings, gpu_gb=GPU_GB)
        self.checked = any(w.peaks is not None for w in windows)        # memory decides who shares
        self.known = any(any(w.usage[w.warm:]) for w in windows)
        self.left_out: dict[str, str] = {}
        self.got: dict[tuple[str, int, int], tuple[tuple[float, float], float]] = {}
        self.payers: dict[tuple[str, int], Payers] = {}     # (fix, period), for the fixes that change the order
        self.hurt: dict[tuple[str, int], Hurt] = {}         # (fix, draw), over all periods
        self.before: dict[int, array] = {}                  # period -> waits now, in seconds
        self.tasks = self._plan()
        # Sharing once more at each other slowdown, such as "share 0.1@1.5". Never ranked.
        self.slowed = [(f"{fix}@{x:g}", draw, k) for x in self.settings.slowdowns
                       for fix, draw, k in self.tasks if fix.startswith("share")]

    def _plan(self) -> list[tuple[str, int, int]]:
        new = [(w, i) for w in self.windows for i in range(w.warm, len(w.jobs))]
        self.big = sum(is_big(w, w.jobs[i]) for w, i in new)
        draws = {"now": 1}
        if self.policy == "fcfs":
            draws["backfill"] = 1
            self.left_out["limits"] = "Time limits do not matter in strict order. They would with backfill."
        else:
            draws["limits"] = 1
        draws |= {f"grow {g}": 1 for g in range(len(GROWTH))}
        if all(growth(w.gpus, GROWTH[0]) == growth(w.gpus, GROWTH[1]) for w in self.windows):
            del draws["grow 1"]         # a small pool, where 5% and 10% are both one GPU
        long = [(w, i) for w, i in new if w.jobs[i].runtime > IDLE_AFTER]
        if self.known and not any(w.usage[i] and w.usage[i][0] <= 0 for w, i in long):
            self.left_out["idle"] = "No job with usage data ran over 2 hours at 0% use."
        elif not long:
            self.left_out["idle"] = "No job ran over 2 hours."
        elif not self.known and self.settings.idle_range:
            two = set(self.settings.idle_range)
            draws |= {f"idle {x:g}": IDLE_DRAWS // len(two) for x in sorted(two) if x > 0}
        elif self.known or self.settings.won_back > 0:
            draws["idle"] = 1 if self.known else IDLE_DRAWS
        self.ones = sum(w.jobs[i].gpus == 1 for w, i in new)
        self.could = (sum(sum(fitting(w, self.settings.gpu_gb, self.settings.fill)) for w in self.windows if w.peaks is not None)
                      if self.checked else sum(may_share(w, i, known) for w in self.windows for known in [any(w.usage[w.warm:])]
                               for i in range(w.warm, len(w.jobs))))
        if self.checked and not self.could:
            self.left_out["share"] = "No two one-GPU jobs are known to fit on one GPU together."
        elif not self.could:
            self.left_out["share"] = (f"No one-GPU job is known to use under {SMALL}% of compute and memory."
                                      if self.known else "No job asked for one GPU.")
        elif not self.known and self.settings.share_range:
            draws |= {f"share {x:g}": 1 if x == 1 else SHARE_DRAWS for x in self.settings.share_range if x > 0}
        elif self.settings.share > 0:
            draws["share"] = 1 if self.settings.share == 1 else SHARE_DRAWS
        draws |= {"small": 1, "small_known": 1}
        most = max(draws.values())
        return [(fix, d, k) for d in range(most) for fix, n in draws.items() if d < n for k in range(len(self.windows))]

    def steps(self) -> Iterator[tuple[int, int]]:
        for n, (fix, draw, k) in enumerate(self.tasks, 1):
            self.got[fix, draw, k] = self._run(fix, draw, self.windows[k], k)
            yield n, len(self.tasks)

    def more_steps(self) -> Iterator[int]:
        """Sharing at the other slowdowns. Run it after steps, so it never holds up the ranking."""
        for n, (fix, draw, k) in enumerate(self.slowed, 1):
            self.got[fix, draw, k] = self._run(fix, draw, self.windows[k], k)
            yield n

    @property
    def all_slowed(self) -> bool:
        return all(x in self.got for x in self.slowed)

    def _count(self, fix: str, draw: int, w: Window, k: int, got: Sequence[float], stopped: int = 0) -> tuple[float, float]:
        """Note who waits longer. Returns hours waited by one-GPU jobs and by the rest."""
        new, h = got[w.warm:], self.hurt.setdefault((fix, draw), Hurt())
        if fix == "now":
            self.before[k] = array("d", new)
        both, pay = split_waits(w, got)
        h.longer += sum(b > a + LONGER for a, b in zip(self.before.get(k, new), new))
        h.big += pay.big
        h.stopped += stopped
        h.waits.extend(x / 3600 for x in new)
        if k == len(self.windows) - 1:
            h.most, h.waits = under(h.waits), array("d")
        self.payers[fix, k] = pay
        return both

    def _run(self, fix: str, draw: int, w: Window, k: int) -> tuple[tuple[float, float], float]:
        """Hours waited, and what the fix adds: seconds of running, GPU-seconds won back, or GPUs."""
        jobs, gpus, policy, extra, stopped = w.jobs, w.gpus, self.policy, 0.0, 0
        name, _, slower = fix.partition("@")
        kind, _, guess = name.partition(" ")
        settings, rng = self.settings, Random(f"{self.seed} {kind} {draw} {k}")       # the same draws for every guess
        if guess and kind != "grow":
            settings = replace(settings, **{"won_back" if kind == "idle" else "share": float(guess)})
        if slower:
            settings = replace(settings, slower=float(slower))
        if fix in ("small", "small_known"):
            got = smallest_first(jobs, gpus, self.settings.patience * 3600, known=fix == "small_known").waits
        elif kind == "share" and w.peaks is not None:
            got, extra = share_checked(w, settings, policy, rng)
        else:
            if kind == "idle":
                jobs, extra = stop_idle(w, settings.won_back, rng)
                stopped = sum(a is not b for a, b in zip(w.jobs, jobs))
            elif kind == "share":
                jobs, extra = share_gpus(w, settings.share, settings.slower, rng)
                gpus *= 2
            elif fix == "limits":
                policy = "easy_oracle"
            elif fix == "backfill":
                policy = "easy"
            elif fix.startswith("grow"):
                extra = growth(gpus, GROWTH[int(fix[-1])])
                gpus += extra
            got = simulate(jobs, gpus, policy).waits
        return self._count(fix, draw, w, k, got, stopped), extra

    def who_pays(self, fix: str) -> dict | None:
        """Waiting of big jobs, and the longest wait, before and after. None until every period is done."""
        n = len(self.windows)
        if not all((x, k) in self.payers for x in ("now", fix) for k in range(n)):
            return None
        side = lambda x: [self.payers[x, k] for k in range(n)]
        return {"jobs": sum(is_big(w, j) for w in self.windows for j in w.jobs[w.warm:]),
                "big_before": sum(p.big for p in side("now")), "big_after": sum(p.big for p in side(fix)),
                "longest_before": max(p.longest for p in side("now")), "longest_after": max(p.longest for p in side(fix))}

    def totals(self) -> dict[str, dict]:
        """For each fix with at least one finished draw: hours waited now and after, and the draws' low and high."""
        out, n = {}, len(self.windows)
        for fix in dict.fromkeys(f for f, _, _ in self.tasks + self.slowed):
            draws = [d for d in range(IDLE_DRAWS) if all((fix, d, k) in self.got for k in range(n))]
            if not draws:
                continue
            each = [[self.got[fix, d, k] for k in range(n)] for d in draws]
            sums = [sum(sum(x[0]) for x in rows) for rows in each]
            average = lambda part: mean(sum(part(x) for x in rows) for rows in each)
            hurt = [self.hurt[fix, d] for d in draws]
            out[fix] = {"one": average(lambda x: x[0][0]), "many": average(lambda x: x[0][1]), "low": min(sums), "high": max(sums),
                        "draws": len(draws), "extra": average(lambda x: x[1]),
                        "run": average(lambda x: x[1]) / 3600 if fix.startswith("share") else 0.0,      # hours of running added
                        "longer": mean(h.longer for h in hurt), "big": mean(h.big for h in hurt),
                        "most": median(h.most for h in hurt),      # one unlucky draw can move it by a day
                        "stopped": mean(h.stopped for h in hurt),
                        "by_window": [mean(sum(rows[k][0]) for rows in each) for k in range(n)]}
        return out
