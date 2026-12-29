"""Which AI model to run on a batch of tasks, and whether the test scores are enough to choose.

docs/math.md has the method. A plan gives whole tasks to each model. It is worth the correct answers it should get.
"""
from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from io import StringIO
from itertools import product
from math import comb, floor, isfinite, log10, sqrt

from .ipw import SummaryProblem, read_summary
from .modelchoice import _join, exact, whole_tasks, wilson

SCHEMA_VERSION = 1
MOST_MODELS = 4
FEW_PROMPTS = 20
STEP = 8                    # prompts added at a time when looking for a test that is big enough
MOST_PROMPTS = 2000         # more than this on each model is not a reasonable test
CLEAR = .10                 # the sign test calls a difference clear below this
MOST_ROWS = 200_000
JOULES_PER_KWH = 3_600_000
EXAMPLE = {
    "schema_version": SCHEMA_VERSION,
    "models": [{"name": "Big", "right": 21, "tested": 24, "seconds": 40, "price": None, "watts": None},
               {"name": "Small", "right": 18, "tested": 24, "seconds": 12, "price": None, "watts": None}],
    "tasks": 3000, "hours": 8, "budget": None, "energy": None, "different": False, "judged": False, "matched": None, "kwh": None,
}


class PickError(ValueError):
    """An input is missing or out of range. The message names it."""


# Inputs

@dataclass(frozen=True, slots=True)
class Tested:
    name: str
    right: int
    tested: int
    seconds: Fraction | None
    price: Fraction | None
    watts: Fraction | None
    cost: Fraction | None = None        # dollars per task: the price, or the electricity of a local model

    @property
    def rate(self) -> Fraction:
        return Fraction(self.right, self.tested)

    def span(self, more: int = 0) -> tuple[Fraction, Fraction]:
        """The likely range of the score, or what it would be after more prompts with the same score."""
        low, high = wilson(self.rate, self.tested + more)
        # The formula gives 1e-17 or 0.9999999999999999 at the ends, which are 0 and 1.
        return exact(low) if self.right else Fraction(0), exact(high) if self.right < self.tested else Fraction(1)


def _number(raw: dict, key: str, where: str, low=0, high=1e9, whole=False) -> Fraction | None:
    x = raw.get(key)
    if x is None:
        return None
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x):
        raise PickError(f"{where} must be a number.")
    if not low <= x <= high:
        raise PickError(f"{where} must be between {low:,} and {high:,.0f}.")
    if whole and x != int(x):
        raise PickError(f"{where} must be a whole number.")
    return exact(x)


@dataclass(frozen=True)
class Job:
    models: tuple[Tested, ...]
    tasks: int
    use: tuple[tuple[Fraction, ...], ...]      # one row per limit, one amount per model
    cap: tuple[Fraction, ...]
    scarce: tuple[str, ...]                    # what each limit is, in a word
    matched: tuple[int, int] | None            # prompts only the first model got right, and only the second

    def plan(self, rates: Sequence[Fraction]):
        """The most correct answers, if these were the true scores. Ties go to the faster model, then the cheaper one."""
        none = Fraction(10 ** 12)
        cost = [[none if x is None else x for x in (m.seconds, m.cost, m.watts)] for m in self.models]
        order = sorted(range(len(rates)), key=lambda j: (-self.models[j].rate, cost[j]))
        got = whole_tasks([rates[j] for j in order], [[row[j] for j in order] for row in self.use], self.cap)
        counts = [0] * len(rates)
        for j, n in zip(order, got.counts):
            counts[j] = n
        return tuple(counts), got.bound

    @cached_property
    def measured(self) -> tuple[int, ...]:
        return self.plan([m.rate for m in self.models])[0]

    def corners(self, more: int = 0) -> list[tuple]:
        """Every combination of low and high scores, with the best plan for each and what it gets right.

        The measured scores lie between, and a plan's shortfall is never larger between corners than at the worst one.
        """
        spans = [m.span(more) for m in self.models]
        return [(rates, *self.plan(rates)) for rates in dict.fromkeys(product(*spans))]

    def risk(self, counts: Sequence[int], corners: list[tuple]) -> tuple[Fraction, tuple[int, ...]]:
        """The most a plan can fall short of the best one, and the plan that beats it by that much."""
        return max(((best - _right(rates, counts), plan) for rates, plan, best in corners), key=lambda x: x[0])

    def holds(self, corners: list[tuple]) -> bool:
        """Whether the measured plan is best at every corner. Moving a few tasks to fill leftover time is not another plan."""
        for rates, plan, best in corners:
            short, moved = best - _right(rates, self.measured), max(abs(a - b) for a, b in zip(plan, self.measured))
            if short and not (short < 1 and moved * 100 < self.tasks):
                return False
        return True

    def settles(self, more: int) -> bool:
        return self.holds(self.corners(more))

    def more_prompts(self) -> int | None:
        """The fewest extra prompts on each model that would settle it if the scores stay the same. None when it takes too many.

        A longer test only narrows each range, so once the plan holds it keeps holding. That lets the search halve the gap.
        """
        most = min(MOST_PROMPTS, self.tasks) // STEP
        if not most or not self.settles(most * STEP):
            return None
        low, high = 0, most
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (low, middle) if self.settles(middle * STEP) else (middle, high)
        return high * STEP

    def clearly_best(self) -> int | None:
        """A model that is at least as good on everything entered, and better on speed or price or power."""
        # A local model's watts are in its cost, so they do not have to be known for an API.
        paid = all(m.cost is not None for m in self.models) and any(m.price is None for m in self.models)
        for i, a in enumerate(self.models):
            def beats(b: Tested) -> bool:
                pairs = [(x, y) for x, y in ((a.seconds, b.seconds), (a.cost, b.cost), *([] if paid else [(a.watts, b.watts)]))
                         if x is not None or y is not None]
                if any(x is None or y is None for x, y in pairs):
                    return False
                return a.rate >= b.rate and all(x <= y for x, y in pairs) and any(x < y for x, y in pairs)
            if a.right and all(beats(b) for j, b in enumerate(self.models) if j != i):
                return i
        return None


def _right(rates: Sequence[Fraction], counts: Sequence[int]) -> Fraction:
    return sum((a * b for a, b in zip(rates, counts)), Fraction(0))


def parse(raw: dict) -> Job:
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raise PickError("These inputs are from another version or are damaged.")
    rows = raw.get("models")
    if not isinstance(rows, list) or not 2 <= len(rows) <= MOST_MODELS or not all(isinstance(r, dict) for r in rows):
        raise PickError(f"Enter 2 to {MOST_MODELS} models.")
    models, kwh = [], _number(raw, "kwh", "Price per kWh", high=1000)
    for i, row in enumerate(rows):
        name = row["name"].strip()[:60] if isinstance(row.get("name"), str) else ""
        name = name or f"Model {i + 1}"
        right = _number(row, "right", f"{name}: number right", whole=True, high=1e6)
        tested = _number(row, "tested", f"{name}: number tested", low=1, whole=True, high=1e6)
        if right is None or tested is None:
            raise PickError(f"{name}: enter the number {'right' if right is None else 'tested'}.")
        if right > tested:
            raise PickError(f"{name}: more right than tested.")
        seconds, price, watts = (_number(row, "seconds", f"{name}: seconds per prompt", high=1e7),
                                 _number(row, "price", f"{name}: price per prompt", high=1e6),
                                 _number(row, "watts", f"{name}: watts", high=1e7))
        power = None if None in (kwh, watts, seconds) else watts * seconds * kwh / JOULES_PER_KWH
        models.append(Tested(name, int(right), int(tested), seconds, price, watts, power if price is None else price))
    if len({m.name for m in models}) < len(models):
        raise PickError("Two models have the same name. Give each its own.")
    tasks = _number(raw, "tasks", "Number of tasks", low=1, whole=True)
    if tasks is None:
        raise PickError("Enter the number of tasks.")

    def each(key: str, what: str, limit: str) -> list[Fraction]:
        for m in models:
            if getattr(m, key) is None:
                raise PickError(f"{m.name}: enter the {what}, or clear the {limit}.")
        return [getattr(m, key) for m in models]

    use, cap, scarce = [(Fraction(1),) * len(models)], [tasks], ["tasks"]
    if (hours := _number(raw, "hours", "Hours available", high=1e6)) is not None:
        use.append(tuple(each("seconds", "seconds per prompt", "hours available")))
        cap.append(hours * 3600)
        scarce.append("time")
    if (budget := _number(raw, "budget", "Money limit")) is not None:
        power = kwh is not None or any(m.watts is not None for m in models)
        what = "price per prompt, or watts, seconds and a price per kWh" if power else "price per prompt"
        use.append(tuple(each("cost", what, "money limit")))
        cap.append(budget)
        scarce.append("money")
    if (energy := _number(raw, "energy", "Energy limit")) is not None:
        watts, seconds = each("watts", "watts", "energy limit"), each("seconds", "seconds per prompt", "energy limit")
        use.append(tuple(w * s for w, s in zip(watts, seconds)))
        cap.append(energy * JOULES_PER_KWH)
        scarce.append("energy")
    return Job(tuple(models), int(tasks), tuple(use), tuple(cap), tuple(scarce), _matched(raw, models))


def _matched(raw: dict, models: list[Tested]) -> tuple[int, int] | None:
    """Counts from the same prompts on two models. Dropped when they do not fit the scores."""
    x = raw.get("matched")
    if x is None or len(models) != 2 or raw.get("different") is True:
        return None
    if not isinstance(x, list) or len(x) != 2 or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in x):
        raise PickError("These inputs are from another version or are damaged.")
    a, b = models
    return tuple(x) if a.tested == b.tested and x[0] - x[1] == a.right - b.right and x[0] <= a.right and x[1] <= b.right else None


# Is one model really better

def sign_test(won: int, lost: int) -> float:
    """Exact two-sided chance of a split at least this uneven, if neither model were better."""
    n = won + lost
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(won, lost) + 1)) / 2 ** n)


def newcombe(a: Tested, b: Tested) -> tuple[float, float]:
    """90% range for a's score minus b's, built from their two ranges."""
    p, q, (l1, u1), (l2, u2) = float(a.rate), float(b.rate), map(float, a.span()), map(float, b.span())
    return p - q - sqrt((p - l1) ** 2 + (u2 - q) ** 2), p - q + sqrt((u1 - p) ** 2 + (q - l2) ** 2)


def _gap(job: Job) -> dict | None:
    if len(job.models) != 2:
        return None
    a, b = job.models
    flip = a.rate < b.rate
    if flip:
        a, b = b, a
    low, high = newcombe(a, b)
    points = float(a.rate - b.rate) * 100
    p = sign_test(*job.matched) if job.matched else None
    clear = p < CLEAR if p is not None else low > 0
    least = f"{low * 100:.1f}" if low >= .0005 else "just above 0"
    scored = f"{a.name} scored {points:.1f} points higher"
    if not points:
        words = f"{a.name} and {b.name} scored the same, so the test does not say which is better."
    elif p is not None:
        won, lost = max(job.matched), min(job.matched)
        verdict = f"{a.name} is clearly better." if clear else "You cannot yet say which model is more accurate."
        words = (f"{verdict} The two differed on {_count(won + lost, 'prompt')}. {a.name} got {won} of those right "
                 f"and {b.name} got {lost}.")
    elif clear:
        words = f"{a.name} is clearly better. It {scored[len(a.name) + 1:]}. The gap is likely {least} to {high * 100:.1f} points."
    else:
        words = (f"You cannot yet say which model is more accurate. {scored}, but the real gap could be anywhere from "
                 f"{-low * 100:.1f} points lower to {high * 100:.1f} higher.")
    return {"clear": clear, "points": points, "low": low * 100, "high": high * 100, "p": p, "words": words}


# The answer

def _count(n: int, thing: str) -> str:
    return f"{n:,} {thing}{'' if n == 1 else 's'}"


def _short(job: Job, counts: Sequence[int]) -> str:
    """A plan in a few words, such as "600 on Big and 400 on Small"."""
    used = [(m.name, n) for m, n in zip(job.models, counts) if n]
    if not used:
        return "nothing"
    if len(used) == 1:
        return f"all {used[0][0]}"
    return _join([f"{n:,} on {name}" for name, n in used])


def _action(job: Job, counts: Sequence[int]) -> str:
    used, left = [(m.name, n) for m, n in zip(job.models, counts) if n], job.tasks - sum(counts)
    if len(used) == 1:
        name, n = used[0]
        return f"Use {name} for all of it." if not left else f"Use only {name}. It gets through {n:,} and leaves {left:,} undone."
    return f"Give {_join([f'{n:,} to {name}' for name, n in used])}.{f' {left:,} are left undone.' if left else ''}"


def _why_not_top(job: Job, counts: Sequence[int]) -> str:
    """Why work goes to a model that did not score highest."""
    best = max(m.rate for m in job.models)
    if all(m.rate == best for n, m in zip(counts, job.models) if n):
        return ""
    top = next(j for j, m in enumerate(job.models) if m.rate == best)
    short = [word for word, row, cap in zip(job.scarce, job.use, job.cap) if row[top] * job.tasks > cap]
    return f" There is not enough {' or '.join(short)} to use {job.models[top].name} for all of it." if short else ""


def _why_best(job: Job, i: int) -> str:
    a, rest = job.models[i], [m for j, m in enumerate(job.models) if j != i]
    better = [word for word, key in (("faster", "seconds"), ("cheaper", "cost"), ("lower power", "watts"))
              if getattr(a, key) is not None and all(getattr(a, key) < getattr(m, key) for m in rest)]
    others = rest[0].name if len(rest) == 1 else "the others"
    score = (f"got more right than {others}" if all(a.rate > m.rate for m in rest)
             else f"scored the same as {others}" if len(rest) == 1 else f"scored at least as well as {others}")
    return f"{a.name} {score}{f' and is {_join(better)}' if better else ', and nothing you entered counts against it'}."


def dollars(x: Fraction | float, most: int = 3) -> str:
    """Cents from $1 up. Below that three digits at most, and two when it is under ten cents."""
    x = float(x)
    if not x or x >= 1:
        return f"${x:,.2f}" if x < 1000 else f"${x:,.0f}"
    digits = f"{x:.{(most - 1 if x >= .1 else 1) - floor(log10(x))}f}"
    while digits.endswith("0") and len(digits) > 4:
        digits = digits[:-1]
    return f"${digits}"


def _costs(job: Job, counts: Sequence[int], gap: dict | None, kwh: bool) -> dict | None:
    """What right answers cost. None when no price or watts were entered."""
    models = job.models
    if all(m.price is None and m.watts is None for m in models):
        return None
    rows = []
    for m in models:
        known = m.cost is not None
        each = m.cost / m.rate * 1000 if known and m.right else None
        rows.append({"name": m.name, "task": float(m.cost) if known else None, "per_1000": None if each is None else float(each),
                     "words": f"{dollars(each)} per 1,000 right" if each is not None else "None right" if known else "Not known",
                     "local": known and m.price is None})
    extra, more = "", None
    if len(models) == 2 and all(m.cost is not None for m in models) and models[0].rate != models[1].rate:
        a, b = sorted(models, key=lambda m: -m.rate)
        points, money = a.rate - b.rate, a.cost - b.cost
        time = None if a.seconds is None or b.seconds is None else (a.seconds - b.seconds) / points
        more = {"dollars": float(money / points), "seconds": None if time is None else float(time)}
        slower = time is not None and time > 0
        if money > 0:
            also = f" and {float(time):,.0f} seconds" if slower else ""
            extra = f"Each extra right answer costs about {dollars(money / points, 2)}{also}."
        else:
            extra = f"{a.name} gets more right and costs {'less' if money < 0 else 'the same'} per task."
            extra += f" Each extra right answer takes about {float(time):,.0f} seconds more." if slower else ""
        if gap and not gap["clear"]:
            extra += " The scores are too close to call, so the difference may not be real."
    used = [(m, n) for m, n in zip(models, counts) if n]
    total = sum(m.cost * n for m, n in used) if used and all(m.cost is not None for m, _ in used) else None
    notes = []
    if any(r["local"] for r in rows):
        notes.append("Local cost is watts x seconds x the price per kWh. It leaves out the computer.")
    if not kwh and any(m.price is None and m.watts is not None for m in models):
        notes.append("Enter a price per kWh to see what a local model costs.")
    words = "" if total is None else "This plan costs under a cent."
    if total is not None and total >= Fraction(1, 100):
        words = f"This plan costs about ${float(total):,.2f}."
    return {"rows": rows, "extra": extra, "more": more, "plan": None if total is None else float(total), "plan_words": words,
            "notes": notes}


def _warnings(raw: dict, job: Job) -> list[str]:
    out, sizes = [], [m.tested for m in job.models]
    if min(sizes) < FEW_PROMPTS:
        few = _join([m.name for m in job.models if m.tested < FEW_PROMPTS])
        out.append(f"Only {_count(min(sizes), 'prompt')} tested on {few}. "
                   f"With fewer than {FEW_PROMPTS}, one lucky answer moves the score a lot.")
    if raw.get("different") is True or len(set(sizes)) > 1:
        out.append("The models did not get the same prompts, so one may have had an easier test.")
    if raw.get("judged") is True:
        out.append("An AI judge gave the scores. Judges make mistakes, so check some answers by hand.")
    return out


def analyze(raw: dict) -> dict:
    """Everything the page shows, in plain data and words."""
    job = parse(raw)
    corners, counts = job.corners(), job.measured
    most, other = job.risk(counts, corners)
    more = None
    if not any(m.right for m in job.models):
        state = "none"
    elif not sum(counts):
        state = "stuck"
    elif job.holds(corners):
        state = "enough"
    elif job.clearly_best() is not None:
        state = "best"
    elif more := job.more_prompts():
        state = "more"
    else:
        state = "unsettled"
        # Testing will not decide it, so take the plan with the least to lose among those that could be best.
        counts = min(dict.fromkeys([counts, *(plan for _, plan, _ in corners)]), key=lambda x: job.risk(x, corners)[0])
        most, other = job.risk(counts, corners)
    left, right, tasks = job.tasks - sum(counts), _right([m.rate for m in job.models], counts), _count(job.tasks, "task")
    change = f"The best plan could change to {_short(job, other)}."
    lose = (f"If you go ahead now and the scores are off, you could miss up to about {_count(max(1, round(most)), 'correct answer')} "
            f"out of {job.tasks:,}.")
    action = _action(job, counts) if sum(counts) else ""
    if state == "none":
        action, verdict = "Do not use these models for this.", "None of them got a single prompt right."
        risk, next_step = "", "Test other models."
    elif state == "stuck":
        action, verdict = "Nothing fits your limits.", "No model that got answers right can finish even one task within them."
        risk, next_step = "", "Raise the limit."
    elif state == "enough":
        verdict = "You know enough to pick a plan. This one is best anywhere in the likely range."
        risk = "If the scores are off, no other plan would get more right." if not most else (
            "If the scores are off, another plan would get less than one more answer right.")
        next_step = "Go ahead. You can stop testing."
    elif state == "best":
        verdict, risk = _why_best(job, job.clearly_best()), lose
        next_step = (f"Go ahead with {job.models[job.clearly_best()].name}." if min(m.tested for m in job.models) >= FEW_PROMPTS
                     else f"Test at least {FEW_PROMPTS} prompts on each model before you rely on this.")
    elif state == "more":
        verdict, risk = f"Test more first. {change}", lose
        next_step = (f"Run about {more} more prompts on each model, then enter the new totals. That should settle it if the scores "
                     "stay the same. It is an estimate.")
    else:
        why = (f"over {MOST_PROMPTS:,} more prompts on each model" if job.tasks > MOST_PROMPTS
               else "about as many prompts as you have tasks, or more")
        verdict = f"More testing is not worth it here. Settling this would take {why}."
        risk = lose
        next_step = "Go ahead with this plan. Of the plans that could be best, it has the least to lose."
        if counts != job.measured:
            next_step += f" By your test scores alone, {_short(job, job.measured)} would do better, but it has more to lose."
    gap = _gap(job)
    return {
        "state": state, "action": action, "verdict": verdict, "risk": risk, "next": next_step,
        "expect": f"About {round(right):,} of {tasks} right, going by your test.{_why_not_top(job, counts)}" if sum(counts) else "",
        "short": f"{_short(job, counts)}{f', {left:,} left undone' if left else ''}",
        "counts": list(counts), "undone": left, "right": float(right), "at_risk": float(most), "other": _short(job, other),
        "more": more, "gap": gap, "costs": _costs(job, counts, gap, raw.get("kwh") is not None), "warnings": _warnings(raw, job),
        "models": [{"name": m.name, "rate": float(m.rate), "low": float(m.span()[0]), "high": float(m.span()[1]),
                    "right": m.right, "tested": m.tested} for m in job.models],
    }


# Files

_YES, _NO = {"1", "true", "yes", "y", "right", "correct", "pass"}, {"0", "false", "no", "n", "wrong", "incorrect", "fail"}


def _read_csv(text: str) -> dict:
    """One row per prompt and model: prompt, model, right, seconds. Prompts are only used to match rows, and are not kept."""
    lines = text.lstrip("\ufeff")
    first = lines.split("\n", 1)[0]
    rows = csv.reader(StringIO(lines, newline=""), delimiter=max(",;\t", key=first.count))
    try:
        head = [x.strip().lower() for x in next(rows, [])]
        missing = [x for x in ("prompt", "model", "right") if x not in head]
        if missing:
            raise PickError(f"The first line must name the columns prompt, model, right and seconds. Missing: {', '.join(missing)}.")
        at = {x: head.index(x) for x in ("prompt", "model", "right", "seconds") if x in head}
        seen: dict[str, dict[str, bool]] = {}
        times: dict[str, list[float]] = {}
        for row in rows:
            if not any(x.strip() for x in row):
                continue
            line, cell = rows.line_num, lambda key: row[at[key]].strip() if key in at and at[key] < len(row) else ""
            prompt, model, right, seconds = cell("prompt"), cell("model"), cell("right").lower(), cell("seconds")
            if not prompt or not model:
                raise PickError(f"Line {line}: the {'model' if prompt else 'prompt'} is missing.")
            if right not in _YES | _NO:
                raise PickError(f"Line {line}: right must be 1 or 0.")
            if prompt in seen.setdefault(model, {}):
                raise PickError(f"Line {line}: {model[:60]} already has a result for this prompt. Keep one row for each.")
            if line > MOST_ROWS:
                raise PickError(f"This file is too long. The most is {MOST_ROWS:,} lines.")
            seen[model][prompt] = right in _YES
            if seconds:
                try:
                    took = float(seconds)
                except ValueError:
                    took = -1.0
                if not 0 <= took <= 1e7:
                    raise PickError(f"Line {line}: seconds must be a number.")
                times.setdefault(model, []).append(took)
    except csv.Error:
        raise PickError("This file is not a readable CSV.") from None
    if not 2 <= len(seen) <= MOST_MODELS:
        raise PickError(f"The file has results for {_count(len(seen), 'model')}. It needs 2 to {MOST_MODELS}.")
    models, notes = [], []
    for name, got in seen.items():
        took = times.get(name, [])
        if took and len(took) < len(got):
            notes.append(f"{name[:60]}: seconds are missing on {_count(len(got) - len(took), 'prompt')}, so the time is left blank.")
        seconds = float(f"{sum(took) / len(took):.6g}") if len(took) == len(got) else None
        models.append({"name": name[:60], "right": sum(got.values()), "tested": len(got), "seconds": seconds, "price": None,
                       "watts": None})
    a, *others = seen.values()
    same = all(x.keys() == a.keys() for x in others)
    matched = None
    if same and len(others) == 1:
        b = others[0]
        matched = [sum(a[p] and not b[p] for p in a), sum(b[p] and not a[p] for p in a)]
    return {"models": models, "different": not same, "matched": matched, "notes": notes}


def _read_ipw(files: list[dict]) -> dict:
    """summary.json files from Intelligence Per Watt, one per model."""
    if not 2 <= len(files) <= MOST_MODELS:
        raise PickError(f"Choose 2 to {MOST_MODELS} summary.json files at once, one for each model.")
    models, notes, sets = [], [], set()
    for i, file in enumerate(files):
        try:
            got = read_summary(file["text"])
        except SummaryProblem as problem:
            raise PickError(f"{file['name']}: {problem}") from None
        row, name = got["row"], (got["row"]["name"] or f"Model {i + 1}")[:60]
        seconds, energy = row["seconds"], row["energy_kj"]
        watts = float(f"{energy * 1000 / seconds:.6g}") if seconds and energy else None
        if seconds is None:
            notes.append(f"{name}: the file does not give the time for one prompt at a time, so seconds are blank.")
        sets.add((got["dataset"], got["queries"]))
        models.append({"name": name, "right": got["resolved"], "tested": got["queries"], "seconds": seconds, "price": row["cost"],
                       "watts": watts})
    if len({m["name"] for m in models}) < len(models):
        for i, m in enumerate(models):
            m["name"] = f"{m['name'][:54]} ({i + 1})"
        notes.append("Some files name the same model, so each got a number.")
    return {"models": models, "different": len(sets) > 1, "matched": None, "notes": notes}


def read_results(files: list[dict]) -> dict:
    """One CSV of test results, or one summary.json for each model."""
    is_json = [f["text"].lstrip("\ufeff \t\r\n").startswith(("{", "[")) for f in files]
    if all(is_json):
        return _read_ipw(files)
    if len(files) != 1:
        raise PickError("Choose one CSV, or one summary.json for each model.")
    return _read_csv(files[0]["text"])


def pick(text: str) -> str:
    try:
        return json.dumps({"error": None, "result": analyze(json.loads(text))})
    except PickError as error:
        return json.dumps({"error": str(error)})


def results(text: str) -> str:
    try:
        return json.dumps({"error": None, "read": read_results(json.loads(text))})
    except PickError as error:
        return json.dumps({"error": str(error)})
