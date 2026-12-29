"""What one job cost everyone else: replay a period without it, and compare how long the others waited.

Economists call this an externality (Naor, 1969). The numbers do not add up across jobs, and nobody is named.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import datetime, timezone

from .engine import simulate
from .fixes import Window


def largest(w: Window, n: int) -> list[int]:
    """The jobs submitted in the period that used the most GPU time, largest first."""
    return sorted(range(w.warm, len(w.jobs)), key=lambda i: (-w.jobs[i].gpus * w.jobs[i].runtime, i))[:n]


def total_wait(w: Window, policy: str, without: int | None = None, later: float = 0) -> float:
    """Hours waited by the period's own jobs, leaving out one if given. With later, that one is submitted later instead."""
    jobs, count = list(w.jobs), list(range(w.warm, len(w.jobs)))
    if without is not None:
        count.remove(without)
        if later:
            jobs[without] = replace(jobs[without], submit=jobs[without].submit + later)
        else:
            del jobs[without]
            count = [i - (i > without) for i in count]
    waits = simulate(jobs, w.gpus, policy).waits
    return sum(waits[i] for i in count) / 3600


def added(w: Window, i: int, policy: str, later: float = 0) -> float:
    """Hours the other jobs waited because of job i. Its own wait does not count. With later, as if it came later."""
    others = simulate(w.jobs, w.gpus, policy).waits if not later else None
    with_it = total_wait(w, policy, i, later) if later else sum(x for k, x in enumerate(others) if k >= w.warm and k != i) / 3600
    return with_it - total_wait(w, policy, i)


LARGEST, SHOWN, DAYS = 20, 5, 7
DAY = 86400
LITTLE = .01        # a smaller share of the waiting is not worth naming


def _day(t: float) -> str:
    d = datetime.fromtimestamp(t, timezone.utc)
    return f"{d.day} {d:%B}"


class JobCosts:
    """The largest jobs of a log, each taken out in turn, and the costliest one moved to later days."""

    def __init__(self, windows: Sequence[Window], policy: str) -> None:
        self.windows, self.policy = windows, policy
        every = [(k, i) for k, w in enumerate(windows) for i in largest(w, LARGEST)]
        size = lambda x: windows[x[0]].jobs[x[1]].gpus * windows[x[0]].jobs[x[1]].runtime
        self.tasks = [*sorted(every, key=lambda x: (-size(x), x))[:LARGEST], *("later",) * DAYS]
        self.now: dict[int, list[float]] = {}               # period -> waits of all its jobs, in hours
        self.got: dict[tuple[int, int], float] = {}
        self.moved: dict[int, float] = {}                   # days later -> hours added then
        self.done = False

    def steps(self) -> Iterator[int]:
        for n, task in enumerate(self.tasks, 1):
            if task == "later":
                self._move(n - len(self.tasks) + DAYS)
            else:
                k, i = task
                w = self.windows[k]
                if k not in self.now:
                    self.now[k] = [x / 3600 for x in simulate(w.jobs, w.gpus, self.policy).waits]
                others = sum(x for m, x in enumerate(self.now[k]) if m >= w.warm and m != i)
                self.got[task] = others - total_wait(w, self.policy, i)
            self.done = n == len(self.tasks)
            yield n

    def _costliest(self) -> tuple[int, int] | None:
        return max(self.got, key=self.got.get, default=None)

    def _move(self, days: int) -> None:
        """Only to days the period still covers. Past its end there is nobody left to hold up."""
        k, i = self._costliest() or (None, None)
        if k is None or self.got[k, i] <= 0:
            return
        w = self.windows[k]
        j = w.jobs[i]
        if j.submit + days * DAY + j.runtime <= max(x.submit for x in w.jobs):
            self.moved[days] = total_wait(w, self.policy, i, days * DAY) - total_wait(w, self.policy, i)

    def view(self) -> dict:
        """No user or account is named, here or anywhere."""
        ranked = sorted(((k, i) for k, i in self.got), key=lambda x: -self.got[x])
        rows = [{"day": _day(w.jobs[i].submit), "gpus": w.jobs[i].gpus, "hours": w.jobs[i].runtime / 3600, "added_h": self.got[k, i]}
                for k, i in ranked[:SHOWN] for w in [self.windows[k]] if self.got[k, i] > 0]
        out = {"done": self.done, "tried": len(self.got), "line": "", "rows": rows, "later": "", "notes": []}
        if len(self.got) < sum(x != "later" for x in self.tasks) or not ranked:
            return out | {"rows": []}
        k, i = ranked[0]
        share = self.got[k, i] / total if (total := sum(self.now[k][self.windows[k].warm:])) else 0
        if share < LITTLE:
            return out | {"line": f"None of the {len(self.got)} largest jobs made others wait much longer.", "rows": []}
        top, where = rows[0], "" if len(self.windows) == 1 else " in its period"
        out["line"] = (f"One {top['gpus']}-GPU job on {top['day']} added about {top['added_h']:,.0f} hours of waiting for others, "
                       f"{share:.0%} of the total{where}.")
        if self.moved:
            days = min(self.moved, key=self.moved.get)
            best, when = self.moved[days], f"{days} day{'s' if days > 1 else ''} later"
            out["later"] = (f"Submitted {when}, it would have added about {max(0, best):,.0f} hours instead. That is hindsight."
                            if best < .95 * top["added_h"] else
                            f"No day tried in the next {max(self.moved)} would have hurt clearly less. That is hindsight.")
        order = "strict order of arrival" if self.policy == "fcfs" else "order of arrival with backfill"
        out["notes"] = ["This job may have been worth it. The point is when it ran.",
                        "These numbers do not add up across jobs, and people would have acted differently.",
                        f"From replaying the log in {order}, once without each of the {len(self.got)} largest jobs."]
        return out
