"""Why jobs waited in a log, and which fix would shorten the queue most. The words are shared by the app and the CLI.

Three parts, in this order: how well a replay matches the log, why jobs waited (recorded times only), and each fix
replayed. When the replay is off by more than MATCH, only the second part is given.
"""

from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from math import inf, isfinite

from . import __version__
from .backtest import Record
from .engine import POLICIES
from .export import export
from .fixcost import PARTS as PARTS
from .fixcost import cost
from .fixes import GPU_GB, GROWTH, IDLE_AFTER, IDLE_RANGE, SHARE_RANGE, SLOWER, SMALL, Fixes, Settings, growth, window
from .importer import ImportProblem, RawLog, prepare
from .job import Job
from .jobcost import JobCosts
from .metrics import rounded
from .reliability import MANY, ONE, by_size
from .report import draw, match_table
from .sharing import FILL
from .waiting import DELAY, Pool, Sizes, split

DAY = 86400
SPAN, SHORTEST = 28 * DAY, 7 * DAY  # length of a replayed period, and the shortest one between two pool sizes
MATCH = 2.0  # a replay further off than this gives no savings
FEW = 20  # a group with fewer jobs says too little to be shown or judged by itself
BARELY = 5  # percent of compute. Below it, GPUs count as held and barely used
# From studies/which_fix: 75% of one-GPU jobs share, 1.2x slower. Upper end of the one-GPU jobs' share of GPU time,
# periods, typical drop in waiting, periods made worse. A test compares it with the study's results.
SHARING = ((0.02, 44, 0, 29), (0.10, 32, 15, 7), (0.30, 18, 44, 2), (1, 6, 83, 0))

NAMES = {"idle": "Stop idle jobs", "share": "Let small jobs share a GPU", "limits": "Better time limits", "backfill": "Use backfill",
         "small": "Smallest jobs first", "small_known": "Smallest first, if run times were known"}
CEILINGS = ("limits", "small_known")       # they use true run times, so nobody reaches them
EFFORT = {
    "idle": "Watch GPU use, and stop jobs that stay at 0% for 2 hours, after a warning. Low use is not always waste: a job may be "
    "loading data, or be a notebook someone is working in.",
    "share": "Turn on GPU sharing, such as NVIDIA MPS, time slicing, or MIG on cards that have it, and let people ask for half a GPU. "
    "Memory is shared too, so check that both jobs fit.",
    "limits": "Show people how long their past jobs ran next to the time they asked for, and lower the default limit. This row "
    "assumes every limit is exactly right, so a gain here is the most you could get. Exact limits can also make the queue longer, "
    "because long ones leave gaps that other jobs fill.",
    "backfill": "A scheduler setting. In Slurm it is SchedulerType=sched/backfill. Jobs need time limits for it to work well.",
    "small": "A scheduler change. The job with the smallest expected run time x GPUs goes first, with backfill around it, and jobs "
    "past the waiting limit go ahead of all others. Slurm has no setting that does exactly this. Its job size factor counts nodes "
    "or CPUs, and SMALL_RELATIVE_TO_TIME divides that by the time limit instead of multiplying. People may also split jobs or ask "
    "for less time to move up.",
    "small_known": "Nothing can do this. It is the same rule with true run times, which nobody knows beforehand. It shows how much "
    "better guesses would be worth.",
    "grow": "Buy or rent. Compare the cost with renting, scheduling and faster code before you decide.",
}
HELD_BACK = "but the order, priorities, limits or free GPUs spread across machines may have held jobs back."
GUESSED = {"idle": "{:.0%} of GPU time held by idle jobs", "share": "{:.0%} of one-GPU jobs sharing"}
COULD = "Could help, but your log cannot show how much"
MEASURE = ("To know, record how much of its GPUs each job uses, and its peak GPU memory. Jobstats and NVIDIA DCGM can do that. "
           "Then load a log that has it.")
LIMITS = (
    "Slurm priorities, fairshare and limits are not modeled.",
    "People may submit more once waits fall, so real gains are probably smaller.",
    "Low use is not always waste.",
    "Sharing is optimistic. It ignores which halves sit on the same GPU, and memory limits.",
)
CHECKED = ("Sharing uses each job's own peak memory. Jobs change, so check again before you turn it on. How much two jobs slow each "
           "other is still a guess.")
UNCHECKED = "Memory was not checked, so this may be too optimistic."
CREDIT = (
    'The fixes follow "Plenty of Room in the Middle" (Sheinberg, Gupta, Plazonic, Halverson, Li, arXiv 2610.36329), which measured '
    "one Princeton cluster and suggested them. G-PUGGs is not connected to its authors."
)


@dataclass(frozen=True, slots=True)
class Ask:
    gpus: int  # in the pool now
    policy: str = "easy"
    partition: str | None = None
    before: tuple[tuple[float, int], ...] = ()  # (date, GPUs in the pool before it), oldest first
    settings: Settings = field(default_factory=Settings)
    gpu_type: str | None = None
    no_slices: bool = False

    @property
    def sizes(self) -> Sizes:
        starts = [-inf, *(t for t, _ in self.before)]
        return list(zip(starts, [*(n for _, n in self.before), self.gpus]))


def read_ask(raw: dict) -> Ask:
    """Check what the page or the command line sends."""

    def number(name, low, high, default, whole=False):
        x = raw.get(name, default)
        if (
            isinstance(x, bool)
            or not isinstance(x, (int, float))
            or not isfinite(x)
            or not low <= x <= high
            or (whole and x != int(x))
        ):
            raise ImportProblem(f"{name} must be {'a whole number ' if whole else ''}from {low:g} to {high:g}.")
        return x

    gpus = int(number("gpus", 1, 100_000, None, True))
    policy = raw.get("policy", "easy")
    if policy not in POLICIES:
        raise ImportProblem(f"Unknown policy {policy!r}.")
    before = []
    for day, size in raw.get("before") or []:
        try:
            when = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        except (TypeError, ValueError):
            raise ImportProblem(f"{day!r} is not a date like 2026-05-10.") from None
        if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 100_000:
            raise ImportProblem(f"The pool size before {day} must be a whole number of at least 1.")
        before.append((when, size))
    if len({t for t, _ in before}) < len(before):
        raise ImportProblem("The same date is listed twice.")
    def ends(name, one, usual, high, default):
        """A low and a high guess. A single number that someone chose earlier stands for both."""
        pair = raw.get(name) or (default if one == usual else (one, one))
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(
                isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= high for x in pair) or pair[0] > pair[1]:
            raise ImportProblem(f"{name} must be a low and a high number from 0 to {high:g}.")
        return tuple(pair)

    won_back, share = number("won_back", 0, 0.5, 0.03), number("share", 0, 1, 0.5)
    given = raw.get("slower") is not None        # a number that someone gives is the only one used, even 1.2
    settings = Settings(
        won_back, share, number("slower", 1, 3, None) if given else SLOWER[0], () if given else SLOWER[1:],
        number("patience", 1, 10_000, 24), None if raw.get("gpu_gb") is None else number("gpu_gb", 1, 100_000, None),
        number("fill", 0.1, 1, FILL),
        ends("idle_range", won_back, 0.03, 0.5, IDLE_RANGE),
        ends("share_range", share, 0.5, 1, SHARE_RANGE),
    )
    # A pool told to see true run times is replayed with the estimates a real scheduler would have.
    return Ask(gpus, "fcfs" if policy == "fcfs" else "easy", raw.get("partition"), tuple(sorted(before)), settings,
               raw.get("gpu_type"), raw.get("no_slices") is True)


def judge(rows: list[dict]) -> dict:
    """How well the replay matches, over all jobs and for each kind. rows come from by_size, all jobs last."""
    all_, ok = rows[-1], rows[-1]["factor"] <= MATCH
    words = (f"The average job really waited {hours(all_['real_h'])}. Replayed, it waits {hours(all_['replayed_h'])}, "
             f"off by {all_['factor']:.2f}x. ")
    words += ("That is close enough to compare fixes. It says how well the past is repeated, not how close the savings are. "
              "Those are different things, and nothing here checks the savings."
              if ok else "That is too far off to compare fixes, so no savings are shown. "
              "Priorities, user limits or a different pool size may explain it.")
    off = [r for r in rows[:-1] if r["factor"] > MATCH]
    failed = [r["who"] for r in off if r["jobs"] >= FEW]
    if ok and (some := [r["who"].lower() for r in off if r["jobs"] < FEW]):
        words += f" It is off by more than {MATCH:g}x for {' and '.join(some)}, but there are fewer than {FEW} of them."
    warning = " ".join(
        f"The replay gets {r['who'].lower()} wrong. They really waited {hours(r['real_h'])} on average, and "
        f"{hours(r['replayed_h'])} in the replay, so no savings are shown for them." for r in off if r["who"] in failed) if ok else ""
    return {"ok": ok, "rows": rows, "words": words, "failed": failed, "warning": warning}


def pct(x: float) -> str:
    return "under 1%" if 0 < x < 0.01 else f"{x:.0%}"


def signed(x: float) -> str:
    """A change in waiting: 16% less, 3% more."""
    return "no change" if round(x * 100) == 0 else f"{abs(x):.0%} {'less' if x > 0 else 'more'}"


def change(row: dict) -> str:
    return ("at most " if row["ceiling"] and round(row["cut"] * 100) > 0 else "") + signed(row["cut"])


def between(ends: list[dict]) -> dict:
    """A fix that rests on a guess, from the low guess to the high one. It is never ranked."""
    low, high = ends[0], ends[-1]
    span = lambda f, key: f(low[key]) if f(low[key]) == f(high[key]) else f"{f(low[key])} to {f(high[key])}"
    return {"id": low["id"], "name": low["name"], "gpus": False, "guess": True, "ceiling": False, "cut": low["cut"],
            "gain": low["gain"], "words": span(signed, "cut"), "sooner": span(sooner, "total_h"), "ends": ends}


def payers(x: dict) -> tuple[bool, str]:
    """Whether big jobs would wait over 25% longer, and who pays, in words."""
    longest = f"The longest wait goes from {hours(x['longest_before'])} to {hours(x['longest_after'])}."
    if not x["jobs"]:
        return False, f"No job here needs a quarter of the pool. {longest}"
    a, b = x["big_before"] / x["jobs"], x["big_after"] / x["jobs"]
    harm = b * 3600 > DELAY and b > 1.25 * a
    if a * 3600 > DELAY:
        words = f"{abs(b / a - 1):.0%} {'longer' if b > a else 'less'}" if round(b / a * 100) != 100 else "about as long"
        words = f"would wait {words}, {hours(a)} to {hours(b)} on average"
    else:
        words = f"would wait {hours(b)} on average, up from {hours(a)}"
    return harm, f"Big jobs, which need a quarter of the pool or more, {words}. {longest}"


def trade(saved: float, run: float) -> str:
    """Waiting against running, for a fix that makes jobs run longer. Both in hours."""
    if run < .5:
        return ""
    words = f"{'Saves' if saved >= 0 else 'Adds'} {abs(saved):,.0f} h of waiting and adds {run:,.0f} h of running."
    if saved < run:
        return words + (" Waiting falls, but jobs finish later overall." if saved >= .5 else " Jobs finish later overall.")
    return words + f" Jobs finish {saved - run:,.0f} h sooner in all."


def sooner(x: float) -> str:
    """Hours sooner or later from submit to finish, over all jobs."""
    return "no change" if round(x) == 0 else f"{abs(x):,.0f} h {'sooner' if x > 0 else 'later'}"


def reach(totals: list[float]) -> str:
    """Hours sooner or later over every slowdown tried, in words. Empty when they all say the same."""
    low, high = round(min(totals)), round(max(totals))
    if low == high:
        return ""
    words = (f"{low:,} to {high:,} h sooner" if low >= 0 else f"{-high:,} to {-low:,} h later" if high <= 0 else
             f"{-low:,} h later to {high:,} h sooner")
    return f"{words}, depending on how much sharing slows jobs"


def hours(x: float) -> str:
    return f"{x * 60:.0f} min" if x < 1 else f"{x:,.1f} h"


def day(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")


class Diagnosis:
    def __init__(self, raw: RawLog, ask: Ask) -> None:
        self.ask = ask
        pool = ask.partition, ask.gpu_type, ask.no_slices
        rows = raw.only(*pool).rows
        if any(r.start is None for r in rows):
            raise ImportProblem("The log has no start times, so it cannot show how long jobs waited. Export the Start column too.")
        self.ready = ready = prepare(raw, max(n for _, n in ask.sizes), *pool)
        # Every job in the log holds its GPUs, including any that are too large to be one of this pool's.
        self.pool = Pool([Record(Job(r.submit, r.runtime, r.gpus), r.start) for r in rows], ask.sizes)
        if over := self.pool.over():
            when, used, size = over
            raise ImportProblem(
                f"On {day(when)} the log shows {used} GPUs in use, but the pool is set to {size}. "
                f"Enter the right size, or the date it changed. At most {raw.only(*pool).peak()} were in use at once in this log, "
                "so that is a first guess to check."
            )
        # sacct lists every job that ended after the start of the export, so before the first end, jobs may be missing.
        self.begin = min(r.end for r in ready.records)
        self.end = max(r.job.submit for r in ready.records) + 1
        self.waiting = split(ready.records, ask.sizes, self.begin, self.end, self.pool)
        if not sum(self.waiting.jobs):
            raise ImportProblem("No job was submitted after the first one ended, so there is nothing to measure.")
        self.windows = [window(ready.records, a, b, n, ready.usage, ready.peaks) for a, b, n in self._periods()]
        self.windows = [w for w in self.windows if w.real]
        self.gb_from = "you" if ask.settings.gpu_gb else "log" if ready.gpu_gb else "guess"
        settings = replace(ask.settings, gpu_gb=ask.settings.gpu_gb or ready.gpu_gb or GPU_GB)
        self.fixes = Fixes(self.windows, ask.policy, settings)
        self.jobs = JobCosts(self.windows, ask.policy)
        self.done = 0

    def _periods(self) -> Iterator[tuple[float, float, int]]:
        """Periods of about 28 days with one pool size each."""
        begin = self.begin
        if self.ready.history_estimates and self.end - begin >= 2 * SPAN:
            begin += SPAN  # the first jobs have no history to estimate from
        sizes = [(max(begin, t), n) for t, n in self.ask.sizes]
        ends = [min(self.end, t) for t, _ in sizes[1:]] + [self.end]
        for (a, n), b in zip(sizes, ends):
            if b <= a or (b - a < SHORTEST and len(sizes) > 1):
                continue
            count = max(1, int((b - a) // SPAN))
            for i in range(count):
                yield a + (b - a) * i / count, a + (b - a) * (i + 1) / count, n

    def steps(self) -> Iterator[tuple[int, int]]:
        slowed = len(self.fixes.slowed)
        total, more = 0, slowed + len(self.jobs.tasks) if self.windows else 0
        for n, total in self.fixes.steps():
            self.done = n
            yield n, total + more
            if n == len(self.windows) and not self._replay_helps():
                more = 0
                if not self.match()["ok"]:
                    return
        if not more:
            return
        # Both come after the ranking, so they never hold up the main answer.
        for n in self.fixes.more_steps():
            yield total + n, total + more
        for n in self.jobs.steps():
            yield total + slowed + n, total + more

    @property
    def ranked(self) -> bool:
        match = self.match()
        return self.done >= len(self.fixes.tasks) or bool(match and not match["ok"])

    def _replay_helps(self) -> bool:
        """The replay matches, and there is a queue to look at."""
        match = self.match()
        return match["ok"] and match["rows"][-1]["replayed_h"] * 3600 >= DELAY

    def match(self) -> dict | None:
        """Recorded waits beside replayed ones, over the same jobs. None before the replay."""
        now = self.fixes.totals().get("now")
        if not self.windows or not now:
            return None
        real, jobs = [0.0, 0.0], [0, 0]
        for w in self.windows:
            for x, j in zip(w.real, w.jobs[w.warm :]):
                real[j.gpus > 1] += x / 3600
                jobs[j.gpus > 1] += 1
        return judge(by_size(jobs, real, [now["one"], now["many"]])) | {"periods": len(self.windows)}

    def why(self) -> dict:
        w = self.waiting
        total, free = sum(w.waited), w.free_share
        by_size = [
            {"who": who, "jobs": n, "waited_h": a, "free_h": f, "mean_h": a / n}
            for who, n, a, f in zip(("One-GPU jobs", "Multi-GPU jobs"), w.jobs, w.waited, w.free)
            if n
        ]
        if not total:
            answer = "No job waited more than a minute."
        elif free < 0.005:
            answer = "For all of the waiting, too few GPUs were free."
        elif free > 0.995:
            answer = f"For none of the waiting were too few GPUs free. Enough were free in total the whole time, {HELD_BACK}"
        else:
            answer = (f"For {1 - free:.0%} of the waiting, too few GPUs were free. For the other {free:.0%}, enough were free in "
                      f"total, {HELD_BACK}")
        out = {
            "answer": answer,
            "waited_h": total,
            "short_h": total - sum(w.free),
            "free_h": sum(w.free),
            "free_share": free,
            "jobs": sum(w.jobs),
            "delayed": sum(w.delayed),
            "by_size": by_size,
            "first": day(self.begin),
            "last": day(self.end),
        }
        out |= {"gave_up": self.ready.quality["gave_up"], "left_out": self.ready.quality["left_out"]}
        return out | {"held": self._held(), "cannot": self._cannot(), "next": self._next(total, free)}

    def _held(self) -> dict:
        records = [r for r in self.ready.records if self.begin <= r.job.submit < self.end]
        work = lambda rs: sum(r.job.gpus * r.job.runtime for r in rs) / 3600
        known = [r for r in records if id(r) in self.ready.usage]
        if not known:
            return {"known": False, "words": "This log has no GPU use, so held but idle GPUs could not be checked."}
        barely = work([r for r in known if self.ready.usage[id(r)][0] < BARELY])
        share = barely / work(known)
        words = (
            f"Jobs that used under {BARELY}% of their GPUs held {barely:,.0f} GPU-hours, {pct(share)} of the hours with usage data."
        )
        if work(known) < 0.95 * work(records):
            words += f" That data covers {work(known) / work(records):.0%} of the GPU-hours."
        return {
            "known": True,
            "gpu_hours": barely,
            "share": share,
            "covered": work(known) / work(records),
            "words": words + " This is part of the shortage, not on top of it.",
        }

    def _cannot(self) -> list[str]:
        w, out = self.waiting, []
        if w.hidden:
            out.append(
                "People may be waiting for free GPUs before they submit. Real waiting could be higher than this log shows. "
                f"There was room for a quarter of the pool {w.big_room:.0%} of the time, yet {w.big_at_once:.0%} of the jobs that "
                "big started within a minute."
            )
        if sum(w.free):
            out.append(
                "Why a job waited while enough GPUs were free. It could be job order, priorities, user limits, or free GPUs spread "
                "across machines."
            )
        running = self.ready.quality["dropped"].get("still running", 0)
        if running:
            out.append(
                f"{running:,} jobs were still running when the log was made and are left out. "
                "Free GPUs near the end may be overstated."
            )
        if w.big < 20:
            out.append(
                f"Whether people wait before they submit. Only {w.big} jobs needed a quarter of the pool, and the check needs 20."
            )
        return out

    def _next(self, total: float, free: float) -> str:
        if not total or total / sum(self.waiting.jobs) * 3600 < DELAY:
            return "Hardly anyone waits. There is no queue to fix."
        if free >= 0.5:
            first = (
                "Use backfill first. It lets small jobs into the gaps."
                if self.ask.policy == "fcfs"
                else "Look at job order, priorities, user limits and how free GPUs are spread across machines first."
            )
            return f"{first} Buying may not fix this, because enough GPUs were already free most of the time."
        if free >= 0.2 and self.ask.policy == "fcfs":
            return "Use backfill first. It lets small jobs into the gaps. Then see how much waiting is left before you buy."
        some = " Part of the waiting has another cause, so check job order and limits too." if free >= 0.2 else ""
        words = "More GPUs, cloud or faster code could help, and so could stopping idle jobs or sharing GPUs."
        return f"{words}{some} Compare the fixes first."

    def fix(self) -> dict | None:
        """The ranked fixes so far. None before the first is ready, or when the replay does not match."""
        match, totals = self.match(), self.fixes.totals()
        if not match or not match["ok"] or len(totals) < 2:
            return None
        now = totals.pop("now")
        before = now["one"] + now["many"]
        if before * 3600 / match["rows"][-1]["jobs"] < DELAY:
            return {"answer": "Hardly anyone waits in the replay, so there is no queue to fix.", "rows": [], "notes": []}
        rows, ends, failed = [], {}, match["failed"]
        slowed = {k: totals.pop(k) for k in list(totals) if "@" in k}
        for key, x in totals.items():
            kind, _, guess = key.partition(" ")
            row = self._row(key if kind == "grow" else kind, now, x, failed)
            if kind == "share":
                row["slowed"] = [{"slower": s, **{k: r[k] for k in ("total_h", "gain", "cut", "weak")}} for s, r in [
                    (self.fixes.settings.slower, row),
                    *((float(k.partition("@")[2]), self._row(kind, now, y, failed)) for k, y in slowed.items()
                      if self.fixes.all_slowed and k.startswith(f"{key}@"))]]
                row["range"] = reach([y["total_h"] for y in row["slowed"]])
            if guess and kind != "grow":
                ends.setdefault(kind, []).append(row | {"at": float(guess), "guess": GUESSED[kind].format(float(guess))})
            else:
                rows.append(row)
        rows.sort(key=lambda r: -r["gain"])
        could = [between(x) for x in ends.values()]
        tried = self.ranked and self.fixes.all_slowed
        costs = cost(rows + could, tried=tried)
        return {
            "answer": costs["answer"],
            "now_h": before,
            "periods": len(self.windows),
            "rows": rows,
            "could": could,
            "hurt": self._hurt(now, failed) | {"jobs": sum(len(w.real) for w in self.windows), "big": self.fixes.big},
            "measure": MEASURE if could else "",
            "costs": costs,
            "tried": tried,
            "effort": [
                {"name": NAMES.get(k, "More GPUs"), "words": EFFORT[k]}
                for k in dict.fromkeys("grow" if r["gpus"] else r["id"] for r in rows + could)
            ],
            "left_out": [{"name": NAMES[k], "words": x} for k, x in self.fixes.left_out.items()],
            "assumed": self._assumed(totals),
            "memory": self.memory() if "share" in ends or "share" in totals or self.fixes.checked else None,
            "caution": self._caution() if "share" in ends or "share" in totals else None,
        }

    def _hurt(self, x: dict, failed: list[str]) -> dict:
        """Who waits longer. A group with too few jobs, or one the replay gets wrong, is left out."""
        jobs = sum(len(w.real) for w in self.windows)
        big = self.fixes.big
        return {"longer": x["longer"] / jobs if jobs >= FEW else None, "most_h": x["most"] if jobs >= FEW else None,
                "big_h": x["big"] / big if big >= FEW and MANY not in failed else None}

    def _row(self, id: str, now: dict, x: dict, failed: list[str]) -> dict:
        """One replayed fix next to today. failed names the kinds of job that the replay gets wrong."""
        cut = lambda a, b: 1 - b / a if a else 0
        before, after, grow = now["one"] + now["many"], x["one"] + x["many"], id.startswith("grow")
        name, add = NAMES.get(id), 0
        if grow:
            share, varied = GROWTH[int(id[-1])], len({w.gpus for w in self.windows}) > 1
            add = growth(self.ask.gpus if varied else self.windows[0].gpus, share)
            name = f"{share:.0%} more GPUs" if varied else f"{add} more GPU{'s' if add > 1 else ''}"
        saved = before - after - x["run"]
        # Sharing only makes one-GPU jobs run longer.
        doubtful = sum(y for who, y in ((ONE, now["one"] - x["one"] - x["run"]), (MANY, now["many"] - x["many"])) if who in failed)
        row = {
            "id": id,
            "name": name,
            "gpus": grow,
            "waited_h": after,
            "cut": cut(before, after),
            # Waiting saved less the running added. It ranks the fixes, as a share of today's waiting.
            "run_h": x["run"],
            "total_h": saved,
            "gain": saved / before,
            "later": round(saved) < 0,
            "stopped": x["stopped"],
            "low": cut(before, x["high"]),
            "high": cut(before, x["low"]),
            "draws": x["draws"],
            "one_cut": None if ONE in failed else cut(now["one"], x["one"]),
            "many_cut": None if MANY in failed else cut(now["many"], x["many"]),
            "weak": saved > 0 and doubtful > saved / 2,      # most of the saving rests on jobs that the replay gets wrong
            "hurt": self._hurt(x, failed),
            "worse": sum(b > a for a, b in zip(now["by_window"], x["by_window"])),
            "ceiling": id in CEILINGS,
            "hindsight": id in CEILINGS,
            "add": add,
            "trade": trade(before - after, x["run"]),
        }
        row["words"] = change(row)
        if id.startswith("small") and (who := self.fixes.who_pays(id)):
            row["harm"], row["pays"] = payers(who)
            row["big"] = who
            row["times"] = "history" if self.ready.history_estimates else "limits"
        return row

    def memory(self) -> dict | None:
        """How many one-GPU jobs could really share, or that nobody checked. None when no job asked for one GPU."""
        f, s = self.fixes, self.fixes.settings
        if not f.ones:
            return None
        size = {"checked": f.checked, "ones": f.ones, "could": f.could, "gpu_gb": s.gpu_gb, "fill": s.fill, "from": self.gb_from}
        if not f.checked:
            return size | {"words": UNCHECKED}
        source = {"you": "you entered", "log": "in the log", "guess": "is a guess, so put in your own"}[self.gb_from]
        have = sum(p is not None and j.gpus == 1 for w in self.windows for p, j in list(zip(w.peaks or [], w.jobs))[w.warm:])
        words = (f"{f.could:,} of {f.ones:,} one-GPU jobs could really share: "
                 + (f"they use under {SMALL}% of compute, and " if f.known else "")
                 + f"their peak memory and another such job's add up to no more than {s.fill * s.gpu_gb:.0f} GB, {s.fill:.0%} of one "
                 f"GPU's {s.gpu_gb:.0f} GB. " + (f"The {s.gpu_gb:.0f} GB {source}." if self.gb_from != "you" else ""))
        if have < f.ones:
            words += f" {f.ones - have:,} have no memory data and are kept apart."
        return size | {"words": words.strip()}

    def _assumed(self, totals: dict) -> list[str]:
        s, out = self.ask.settings, []
        new = sum(j.gpus * j.runtime for w in self.windows for j in w.jobs[w.warm :])
        kinds = {k.split(" ")[0] for k in totals}
        if not self.fixes.known and "idle" in kinds:
            low, high = s.idle_range
            out.append(f"Stopping idle jobs: the log does not show use, so {low:.0%} and {high:.0%} of the GPU time held by idle jobs "
                       "are guesses. Random long jobs are cut to 2 hours until that is won back.")
        if not self.fixes.known and "share" in kinds:
            low, high = s.share_range
            out.append(f"Sharing: {low:.0%} and {high:.0%} of the one-GPU jobs sharing are guesses, and so is that they run "
                       f"{s.slower:g}x as long.{self._others()}")
        if "idle" in totals:
            x = totals["idle"]
            out.append(
                f"Stopping idle jobs: jobs at 0% use end after {IDLE_AFTER // 3600} hours. That wins back "
                f"{x['extra'] / new:.1%} of the "
                "GPU time."
                if self.fixes.known
                else f"Stopping idle jobs: the log does not show use, so this assumes idle jobs hold "
                f"{s.won_back:.1%} of the GPU time. "
                f"Random long jobs are cut to 2 hours until that is won back ({x['extra'] / new:.1%} on average), "
                f"in {x['draws']} random draws."
            )
        if "share" in totals:
            x = totals["share"]
            who = ("one-GPU jobs that could really share" if self.fixes.checked else
                   f"one-GPU jobs that use under {SMALL}% of compute and memory" if self.fixes.known else "one-GPU jobs")
            out.append(
                f"Sharing: {s.share:.0%} of the {who} are put two to a GPU. They run {s.slower:g}x as long"
                f"{', even when nobody joins them' if self.fixes.checked else ''}. "
                f"That adds {x['extra'] / 3600:,.0f} hours of running.{self._others()}"
            )
        if "small" in totals:
            guess = "guessed from each user's earlier jobs" if self.ready.history_estimates else "taken from the time limits"
            out.append(
                f"Smallest jobs first: size is run time x GPUs, with run times {guess}. "
                f"A job that has waited over {s.patience:g} hours goes ahead of all others."
            )
        out.append(
            f"Every row replays the same {sum(len(w.real) for w in self.windows):,} jobs with "
            f"{'strict order' if self.ask.policy == 'fcfs' else 'backfill'}, in {len(self.windows)} "
            f"period{'s' if len(self.windows) > 1 else ''}."
        )
        return out

    def _others(self) -> str:
        """The slowdowns that do not rank."""
        others = self.fixes.settings.slowdowns
        return f" {' and '.join(f'{x:g}x' for x in others)} are replayed too, but do not change the ranking." if others else ""

    def _caution(self) -> str:
        new = [j for w in self.windows for j in w.jobs[w.warm :]]
        share = sum(j.runtime for j in new if j.gpus == 1) / sum(j.gpus * j.runtime for j in new)
        i = min(bisect_right([top for top, *_ in SHARING], share), len(SHARING) - 1)
        top, periods, typical, worse = SHARING[i]
        band = "under 2%" if i == 0 else "over 30%" if i == len(SHARING) - 1 else f"{SHARING[i - 1][0]:.0%} to {top:.0%}"
        return (
            f"One-GPU jobs used {pct(share)} of the GPU time here. In the Helios logs, sharing cut waiting by {typical}% "
            "in the typical "
            f"period with {band}, and made {worse} of {periods} worse. Your own replay decides, not this rule."
        )

    def view(self) -> dict:
        match, ranked = self.match(), self.ranked
        finished = ranked and (self.jobs.done or not (match and self._replay_helps()))
        view = {
            "error": None,
            "version": __version__,
            "gpus": self.ask.gpus,
            "policy": self.ask.policy,
            "log": self.ready.quality["hash"],
            "sizes": [{"until": day(t), "gpus": n} for t, n in self.ask.before],
            "warnings": self.ready.quality["warnings"],
            "match": match,
            "why": self.why(),
            "fixes": self.fix(),
            "ranked": ranked,
            "one_job": self.jobs.view() if match and self._replay_helps() else None,
            "mixed": self.ready.quality["mixed"],
            "limits": [*LIMITS[:-1], CHECKED if self.fixes.checked else LIMITS[-1]],
            "credit": CREDIT,
            "finished": finished,
            "seed": self.fixes.seed,
            "settings": {"gpus": self.ask.gpus, "policy": self.ask.policy, "partition": self.ask.partition,
                         "gpu_type": self.ask.gpu_type, "no_slices": self.ask.no_slices,
                         "before": [[day(t), n] for t, n in self.ask.before], **asdict(self.fixes.settings)},
        }
        return rounded(view)


TOTAL = ("Change in total time from submit to finish, waiting plus running, over all jobs. A stopped idle job's own shorter run is "
         "not counted as a gain.")


def holds(costs: dict | None) -> list[str]:
    """What goes under the answer: whether it holds up, and what to measure first if not. Empty in a result saved before this."""
    x = (costs or {}).get("holds")
    return [y for y in (f"{x['line']} {x['note']}".strip(), x["measure"]) if y] if x else []


def caveats(v: dict) -> list[str]:
    """What belongs directly under the main answer."""
    return [x for x in (v.get("mixed"), (v["match"] or {}).get("warning")) if x]


HURT = ("The largest jobs need a quarter of the pool or more. A job waits longer when it waits over a minute more than in the replay "
        f"of today. Groups of fewer than {FEW} jobs, and jobs that the replay gets wrong, are left out.")


def hurt_table(fixes: dict) -> tuple[list[str], list[list[str]]]:
    """For each fix: who waits longer, how the largest jobs fare, and the wait 95 in 100 jobs were under."""
    now = fixes["hurt"]
    span = lambda x: "left out" if x is None else hours(x)

    def big(x):
        if x is None:
            return "left out"
        a, b = now["big_h"], x
        return hours(b) + (f", {signed(1 - b / a)}" if a * 3600 > DELAY else "")

    line = lambda name, h: [name, "left out" if h["longer"] is None else pct(h["longer"]), big(h["big_h"]), span(h["most_h"])]
    rows = [["Today", "", span(now["big_h"]), span(now["most_h"])], *(line(r["name"], r["hurt"]) for r in fixes["rows"])]
    rows += [line(f"{r['name']}, if {e['guess']}", e["hurt"]) for r in fixes.get("could", []) for e in r["ends"]]
    return ["Fix", "Jobs that wait longer", "Average wait, largest jobs", "95 in 100 jobs wait under"], rows


def left(x: dict) -> str:
    return f"{x['jobs']:,} {x['what']}"


def totals(r: dict, now: float) -> list[str]:
    """One fix: hours of waiting, of running, and of both."""
    more = lambda x: "no change" if round(x) == 0 else f"{abs(x):,.0f} h {'more' if x > 0 else 'less'}"
    stopped = f", {r['stopped']:,.0f} jobs stopped" if round(r["stopped"]) else ""
    wide = f" ({r['range']})" if r.get("range") else ""
    return [r["name"], more(r["waited_h"] - now), more(r["run_h"]) + stopped, sooner(r["total_h"]) + wide]


def blocks(v: dict, name: str) -> list[tuple]:
    """The report, in the same blocks as the other one."""
    why, fixes, match = v["why"], v["fixes"], v["match"]
    out = [("h1", f"Why jobs wait: {name}"), ("answer", why["answer"])]
    if fixes:
        costs = fixes.get("costs") or {}
        out.append(("answer", costs.get("answer") or fixes["answer"]))       # costs may be at someone's own prices
        out += [("p", x) for x in (*holds(costs), costs.get("scope")) if x]
    out += [("p", x) for x in caveats(v)]
    out += [("h2", "How well this matches your cluster"), ("p", match["words"] if match else "No period was long enough to replay.")]
    if match:
        out.append(match_table(match["rows"]))
    out += [
        ("p", LIMITS[0]),
        ("h2", "Why jobs waited"),
        (
            "p",
            f"{why['delayed']:,} of {why['jobs']:,} jobs waited over a minute, {why['waited_h']:,.0f} job-hours in all, "
            f"from {why['first']} to "
            f"{why['last']}. These are recorded times, not a simulation.",
        ),
        (
            "table",
            ["Waiting", "Not enough GPUs free", "Enough were free", "Total", "Average wait"],
            [
                [
                    r["who"],
                    f"{r['waited_h'] - r['free_h']:,.0f} h",
                    f"{r['free_h']:,.0f} h",
                    f"{r['waited_h']:,.0f} h",
                    hours(r["mean_h"]),
                ]
                for r in why["by_size"]
            ],
        ),
        ("p", why["held"]["words"]),
        *job_blocks(v.get("one_job")),
        *([("h3", "Jobs that never started"), ("p", why["gave_up"]["words"])] if why.get("gave_up") else []),
        *([("h3", "Rows left out"), ("ul", [left(x) for x in why["left_out"]])] if why.get("left_out") else []),
        ("h3", "What this log cannot show"),
        ("ul", why["cannot"]),
        ("h3", "What to do next"),
        ("p", why["next"]),
    ]
    out.append(("h2", "Which fix would help most"))
    if not fixes:
        out.append(("p", "No savings are shown, because the replay does not match what happened."))
    elif not fixes["rows"]:
        out.append(("p", fixes["answer"]))
    else:
        costs = fixes.get("costs")
        spread = lambda r: f"{signed(r['low'])} to {signed(r['high'])}" if r["draws"] > 1 else ""
        out += [
            ("p", TOTAL),
            ("bars", [(r["name"], r["total_h"], sooner(r["total_h"])) for r in fixes["rows"]]),
            ("table", ["Fix", "Waiting", "Running", "Submit to finish"], [totals(r, fixes["now_h"]) for r in fixes["rows"]]),
            (
                "table",
                ["Fix", "Waiting", "Range", "One-GPU jobs", "Multi-GPU jobs", "Made worse"],
                [
                    [
                        r["name"],
                        r["words"],
                        spread(r),
                        *("not shown" if x is None else signed(x) for x in (r["one_cut"], r["many_cut"])),
                        f"{r['worse']} of {fixes['periods']}",
                    ]
                    for r in fixes["rows"]
                ],
            ),
            ("p", "Range is over the random draws. Made worse counts the periods where waiting grew."),
            *([("h3", "Who waits longer"), ("table", *hurt_table(fixes)), ("p", HURT)] if fixes.get("hurt") else []),
            *[("p", f"{r['name']}: {r['pays']}") for r in fixes["rows"] if r.get("pays")],
            *([("p", f"Sharing: {t}") for t in [next((r.get("trade") for r in fixes["rows"] if r["id"] == "share"), "")] if t]),
            *([("h3", "What each fix costs"), ("p", costs["line"]),
               ("table", ["Fix", "Waiting", "Cost a month", "What that covers"],
                [[r["name"], r["drop"], f"${r['month']:,.0f}", r["covers"]] for r in costs["rows"]]),
               ("p", costs["note"]), ("p", f"Next: {costs['next']}")] if costs else []),
            *([("p", f"Sharing: {fixes['memory']['words']}")] if fixes.get("memory") else []),
            ("ul", [*fixes["assumed"], *(f"{x['name']}: {x['words']}" for x in fixes["left_out"])]),
        ]
        if fixes.get("could"):
            out += [("h3", COULD), ("table", ["Fix", "If", "Waiting", "Running", "Submit to finish"], [
                [r["name"], e["guess"], *totals(e, fixes["now_h"])[1:]] for r in fixes["could"] for e in r["ends"]]),
                ("p", f"The low and high numbers are guesses too. {fixes['measure']}")]
        if fixes["caution"]:
            out.append(("p", fixes["caution"]))
        out += [("h3", "What each would take"), ("ul", [f"{x['name']}: {x['words']}" for x in fixes["effort"]])]
    sizes = "".join(f", {x['gpus']} before {x['until']}" for x in v["sizes"])
    return [
        *out,
        ("h2", "Limits"),
        ("ul", [*v["limits"], *v["warnings"]]),
        ("p", v["credit"]),
        ("h2", "Reproduce"),
        (
            "table",
            ["Item", "Value"],
            [["G-PUGGs version", v["version"]], ["Pool", f"{v['gpus']} GPUs{sizes}, policy {v['policy']}"], ["Log hash", v["log"]]],
        ),
    ]


def job_blocks(x: dict | None) -> list[tuple]:
    if not x or not x["line"]:
        return []
    table = ("table", ["Day", "GPUs", "Ran for", "Waiting added for others"],
             [[r["day"], str(r["gpus"]), hours(r["hours"]), hours(r["added_h"])] for r in x["rows"]])
    return [("h3", "What one job cost everyone else"), ("p", x["line"]), *([table] if x["rows"] else []),
            ("ul", [y for y in (x["later"], *x["notes"]) if y])]


def report(v: dict, name: str, form: str) -> str:
    """form is html, md, json or csv."""
    if form in ("json", "csv"):
        return export("Why jobs wait", {k: x for k, x in v.items() if k not in ("settings", "seed", "version", "error")},
                      {"name": name, "log": v["log"], **v["settings"]}, v["seed"], form)
    return draw(blocks(v, name), f"Why jobs wait: {name}", form)


def costs(text: str) -> str:
    """For the app: what the ranked fixes cost at someone's own prices. No replay is needed."""
    try:
        ask = json.loads(text)
        return json.dumps({"error": None, "costs": rounded(cost(ask["rows"], ask["prices"], ask.get("tried") is True))})
    except (ImportProblem, ValueError) as problem:
        return json.dumps({"error": str(problem)})


def start(raw: RawLog | None, text: str) -> tuple[Diagnosis | None, str]:
    """For the app: a diagnosis with the waiting already split, or the reason there is none."""
    try:
        if raw is None:
            raise ImportProblem("Import a job log first.")
        return (d := Diagnosis(raw, read_ask(json.loads(text)))), json.dumps(d.view())
    except ImportProblem as problem:
        return None, json.dumps({"error": str(problem)})
