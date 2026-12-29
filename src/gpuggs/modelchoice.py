"""Which AI model to use when tasks, energy, money or machine time run out.

docs/bigger-model.md has the formulas. Every number is held as an exact fraction, so there are no tolerances: an
allocation fits its limits or it does not.
"""
from __future__ import annotations

import heapq
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from functools import cached_property
from itertools import combinations
from math import ceil, floor, isfinite, lcm, sqrt

SCHEMA_VERSION = 1
MJ_PER_KWH = Fraction(18, 5)
LIMITS = ("tasks", "energy", "budget", "hours")      # per day: count, MJ, dollars, machine-hours
MOST_MODELS = 6
STEPS = 200                   # searches for whole tasks stop after this many corner-point problems
MAP_SIZE = (24, 16)           # cells: tasks across, energy down
FEW_TASKS = 100               # below this the success rate gets a range
Z90 = 1.6448536269514722      # normal quantile for a 90% interval

# Table 23 of arXiv 2610.30858v2, 2 November 2026, checked against the PDF on 28 December 2026.
_ROWS = [("GLM 5.2", "8x H200", 74.19, 1.92, 430, [126.0, 222.4]), ("Qwen3.6-27B", "8x H100", 67.81, 4.12, 516, [92.2, 163.2]),
         ("Gemma 4 31B", "8x H100", 41.38, .86, 97, [239.5, 642.9]), ("GPT-OSS 120B", "8x H100", 39.73, 1.98, 137, [152.5, 429.2]),
         ("GPT-OSS 20B", "8x H100", 35.88, 1.12, 103, [180.7, 536.4])]
EXAMPLE = {
    "schema_version": SCHEMA_VERSION,
    "models": [{"name": n, "machine": m, "value": v, "cost": c, "energy_kj": e, "range": r} for n, m, v, c, e, r in _ROWS],
    "expert_hours": 1, "wage": 50, "scale": 1, "review": 0, "missed": 0,
    "own_machine": False, "electricity": 0,
    "limits": {"tasks": 1000, "energy": 500, "budget": None, "hours": None},
    "raise": {"tasks": 10, "energy": 10, "budget": 10, "hours": 1},
    "percent": 20,
}


class ChoiceError(ValueError):
    """An input is missing or out of range. The message names it."""


# Solving. Inputs may be ints, floats or fractions. A float counts as the decimal it prints as, so .1 is one tenth.

def exact(x: float | Fraction) -> Fraction:
    return Fraction(repr(x)) if isinstance(x, float) else Fraction(x)


def _whole_numbers(row: Sequence) -> list[int]:
    """The row times its smallest common denominator."""
    row = [exact(x) for x in row]
    by = lcm(*(x.denominator for x in row))
    return [int(x * by) for x in row]


def _linear(a: list[list[int]]) -> tuple[list[int], int] | None:
    """Solve a square system given as rows with the right side last. Unknown i is tops[i] / det. None when singular."""
    a, n, last, sign = [row[:] for row in a], len(a), 1, 1
    for c in range(n):
        p = next((i for i in range(c, n) if a[i][c]), None)
        if p is None:
            return None
        if p != c:
            a[c], a[p], sign = a[p], a[c], -sign
        for i in range(n):
            if i != c:     # Bareiss elimination: every division is exact
                a[i] = [(a[c][c] * x - a[i][c] * y) // last for x, y in zip(a[i], a[c])]
        last = a[c][c]
    return [sign * a[i][n] for i in range(n)], sign * last


def corners(use: list[list[int]], cap: list[int], n: int) -> Iterator[tuple]:
    """Every corner of the allowed region: models used, limits met exactly, then amounts as tops over det."""
    yield (), (), [], 1
    for k in range(1, min(n, len(cap)) + 1):
        for some in combinations(range(n), k):
            for tight in combinations(range(len(cap)), k):
                got = _linear([[use[r][j] for j in some] + [cap[r]] for r in tight])
                if got is None:
                    continue
                tops, det = got if got[1] > 0 else ([-x for x in got[0]], -got[1])
                if min(tops) >= 0 and all(sum(use[r][j] * x for j, x in zip(some, tops)) <= cap[r] * det
                                          for r in range(len(cap)) if r not in tight):
                    yield some, tight, tops, det


def _simplex(gain: list[int], rows: list[list[int]]) -> tuple[list[int], int, list[int], bool, bool]:
    """Walk from corner to better corner in whole numbers until none is better. Rows have the limit last, never negative.

    Gives the amounts over their denominator, the limits met exactly, whether no other mix is as good, and whether the
    corner is met by those limits alone. Bland's rule keeps it from going in circles.
    """
    n, m, last = len(gain), len(rows), 1
    a = [row[:] for row in rows] + [[-g for g in gain] + [0]]
    top, left = list(range(n)), list(range(n, n + m))       # model j is j, and what is left of limit r is n + r
    while enter := [c for c in range(n) if a[m][c] < 0]:
        c = min(enter, key=top.__getitem__)
        r = None
        for i in range(m):
            if a[i][c] > 0:
                ahead = -1 if r is None else a[i][n] * a[r][c] - a[r][n] * a[i][c]
                if ahead < 0 or ahead == 0 and left[i] < left[r]:
                    r = i
        if r is None:
            raise ChoiceError("Nothing limits the number of tasks. Set at least one limit.")
        pivot, by = a[r], a[r][c]
        for i, row in enumerate(a):
            if i != r:
                f = row[c]
                a[i] = [(x * by - f * y) // last for x, y in zip(row, pivot)]      # exact, as in _linear
                a[i][c] = -f
        pivot[c], last = last, by
        top[c], left[r] = left[r], top[c]
    x = [0] * n
    for i, j in enumerate(left):
        if j < n:
            x[j] = a[i][n]
    return x, last, sorted(j - n for j in top if j >= n), all(a[m][:n]), all(row[n] for row in a[:m])


def solve(net: Sequence, use: Sequence[Sequence], cap: Sequence) -> tuple[Fraction, list[Fraction]]:
    """The best mix when tasks can be split: maximize net x with use x <= cap and x >= 0.

    When several mixes are equally good it checks every corner and takes the first, so the choice does not depend on the path.

    use has one row per limit and nothing in it is negative. Raises ChoiceError when nothing limits a useful model.
    """
    net = [exact(x) for x in net]
    rows = [_whole_numbers([*u, c]) for u, c in zip(use, cap)]
    if any(worth > 0 and not any(row[j] for row in rows) for j, worth in enumerate(net)):
        raise ChoiceError("Nothing limits the number of tasks. Set at least one limit.")
    keep = [j for j in range(len(net)) if net[j] > 0 and not any(_beats(net, rows, i, j) for i in range(len(net)))]
    x = [Fraction(0)] * len(net)
    if not keep:
        return Fraction(0), x
    gain = _whole_numbers([net[j] for j in keep])
    amounts, of, _, only, _ = _simplex(gain, [[*(row[j] for j in keep), row[-1]] for row in rows])
    where = range(len(keep)), amounts
    if not only:
        best, of, where = 0, 1, ((), [])
        for some, _, tops, det in corners([[row[j] for j in keep] for row in rows], [row[-1] for row in rows], len(keep)):
            worth = sum(gain[j] * x for j, x in zip(some, tops))
            if worth * of > best * det:
                best, of, where = worth, det, (some, tops)
    for j, top in zip(*where):
        x[keep[j]] = Fraction(top, of)
    return sum((a * b for a, b in zip(net, x)), Fraction(0)), x


def _beats(net: Sequence, rows: Sequence[Sequence], i: int, j: int) -> bool:
    """Whether model i is worth at least as much as j and uses no more of any limit. Equal models do not beat each other."""
    if i == j or net[i] < net[j] or any(row[i] > row[j] for row in rows):
        return False
    return net[i] > net[j] or any(row[i] < row[j] for row in rows)


@dataclass(frozen=True, slots=True)
class Whole:
    counts: list[int]
    worth: Fraction
    bound: Fraction      # no allocation of whole tasks is worth more
    steps: int

    @property
    def gap(self) -> Fraction:
        return self.bound - self.worth


def whole_tasks(net: Sequence, use: Sequence[Sequence], cap: Sequence, steps: int = STEPS) -> Whole:
    """The best mix of whole tasks, by branch and bound on `solve`. Stops early after a number of steps."""
    net, use, cap = [exact(x) for x in net], [[exact(x) for x in row] for row in use], [exact(x) for x in cap]
    n, worth_of = len(net), lambda x: sum((a * b for a, b in zip(net, x)), Fraction(0))

    def relaxed(low, high):
        """The best mix with low <= x <= high, or None when low already breaks a limit."""
        left = [c - sum(a * b for a, b in zip(row, low)) for row, c in zip(use, cap)]
        if any(c < 0 for c in left):
            return None
        free = [j for j in range(n) if high[j] is None or high[j] > low[j]]
        rows = [[row[j] for j in free] for row in use]
        for i, j in enumerate(free):
            if high[j] is not None:
                rows.append([int(k == i) for k in range(len(free))])
                left.append(high[j] - low[j])
        x = [Fraction(a) for a in low]
        for j, more in zip(free, solve([net[j] for j in free], rows, left)[1]):
            x[j] += more
        return worth_of(x), x

    def filled(x):
        """Round down, then add whole tasks while they fit, the most valuable first."""
        x = [floor(a) for a in x]
        left = [c - sum(a * b for a, b in zip(row, x)) for row, c in zip(use, cap)]
        for j in sorted(range(n), key=lambda j: -net[j]):
            if net[j] > 0:
                more = floor(min(c / row[j] for row, c in zip(use, left) if row[j]))
                x[j] += more
                left = [c - row[j] * more for row, c in zip(use, left)]
        return x

    bound, x = relaxed([0] * n, [None] * n)
    best = filled(x)
    worth, done, ties = worth_of(best), 1, 0
    heap = [(-bound, ties, x, [0] * n, [None] * n)]
    while heap and -heap[0][0] > worth:
        if done >= steps:
            return Whole(best, worth, -heap[0][0], done)
        _, _, x, low, high = heapq.heappop(heap)
        j = max(range(n), key=lambda j: abs(x[j] - round(x[j])))
        if x[j].denominator == 1:       # already whole, and nothing left is worth more
            best, worth = [int(a) for a in x], worth_of(x)
            break
        for lo, hi in ((low, [floor(x[j]) if k == j else h for k, h in enumerate(high)]),
                       ([ceil(x[j]) if k == j else a for k, a in enumerate(low)], high)):
            if hi[j] is not None and lo[j] > hi[j]:
                continue
            done += 1
            got = relaxed(lo, hi)
            if got is None or got[0] <= worth:
                continue
            tried = filled(got[1])
            if worth_of(tried) > worth:
                best, worth = tried, worth_of(tried)
            ties += 1
            heapq.heappush(heap, (-got[0], ties, got[1], lo, hi))
    return Whole(best, worth, worth, done)


# Inputs

@dataclass(frozen=True, slots=True)
class Model:
    name: str
    machine: str
    value: Fraction | None        # published value per task, or None when it comes from the success rate
    success: Fraction | None
    cost: Fraction
    energy: Fraction | None       # MJ per task
    seconds: Fraction | None      # machine time per task
    tested: int | None            # tasks behind the success rate
    range: tuple | None           # published range of net value per MJ
    boost: Fraction = Fraction(1)

    @property
    def label(self) -> str:
        return f"{self.name} on {self.machine}" if self.machine else self.name


@dataclass(frozen=True)
class Choice:
    models: tuple[Model, ...]
    success_value: Fraction       # expert hours x wage
    scale: Fraction
    review: Fraction
    missed: Fraction
    electricity: Fraction         # dollars per kWh, 0 unless the person pays for power separately
    own: bool
    limits: dict[str, Fraction]   # only those in use
    off: dict[str, str] = field(default_factory=dict)      # limit -> why it cannot be used

    def cost(self, m: Model) -> Fraction:
        return m.cost + (self.electricity * m.energy / MJ_PER_KWH if self.electricity else 0)

    def net(self, m: Model) -> Fraction:
        value = (m.value if m.value is not None else m.success * self.success_value) * self.scale
        misses = 0 if m.success is None else (1 - m.success) * self.missed
        return (value - self.cost(m) - self.review - misses) * m.boost

    @cached_property
    def _problem(self) -> tuple[list, list, list]:
        amount = {"tasks": lambda m: Fraction(1), "energy": lambda m: m.energy, "budget": self.cost,
                  "hours": lambda m: m.seconds / 3600}
        use = [[amount[k](m) for m in self.models] for k in self.limits]
        return [self.net(m) for m in self.models], use, list(self.limits.values())

    def problem(self) -> tuple[list, list, list]:
        """Net value per task, use of each limit, and the limits. Worked out once, and not to be changed by the caller."""
        return self._problem

    def mix(self) -> list[Fraction]:
        return solve(*self.problem())[1]

    def used(self) -> frozenset[int]:
        """The answer: which models get tasks."""
        return frozenset(j for j, x in enumerate(self.mix()) if x)


def _number(data: dict, key: str, where: str, low=0, high=1e12, optional=False) -> Fraction | None:
    x = data.get(key)
    if x is None and optional:
        return None
    if x is None:
        raise ChoiceError(f"{where} is missing.")
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x):
        raise ChoiceError(f"{where} must be a number.")
    if not low <= x <= high:
        raise ChoiceError(f"{where} must be between {low:g} and {high:g}.")
    return exact(x)


def _model(raw: dict, i: int) -> Model:
    if not isinstance(raw, dict):
        raise ChoiceError(f"Model {i + 1} is not readable.")
    text = lambda key: raw.get(key).strip()[:80] if isinstance(raw.get(key), str) else ""
    name = text("name") or f"Model {i + 1}"
    value = _number(raw, "value", f"{name}: value per task", -1e9, 1e9, optional=True)
    if value is None and "success" not in raw:
        raise ChoiceError(f"{name}: value per task is missing.")
    success = None if value is not None else _number(raw, "success", f"{name}: success rate", 0, 1)
    seconds = _number(raw, "seconds", f"{name}: machine time per task", 0, 1e9, optional=True)
    price = _number(raw, "machine_price", f"{name}: machine price per hour", 0, 1e6, optional=True)
    cost = _number(raw, "cost", f"{name}: cost per task", 0, 1e9, optional=True)
    if cost is None and price is not None and seconds is not None:
        cost = price * seconds / 3600
    if cost is None:
        raise ChoiceError(f"{name}: cost per task is missing. Enter it, or enter the machine time per task and a price per hour.")
    energy = _number(raw, "energy_kj", f"{name}: energy per task", 0, 1e12, optional=True)
    tested = _number(raw, "tested", f"{name}: tasks tested", 1, 1e9, optional=True)
    span = raw.get("range")
    return Model(name, text("machine"), value, success, cost, None if energy is None else energy / 1000, seconds,
                 None if tested is None or value is not None else int(tested), tuple(span) if value is not None and span else None)


def parse(raw: dict) -> Choice:
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raise ChoiceError("These inputs are from another version or are damaged.")
    rows = raw.get("models")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MOST_MODELS:
        raise ChoiceError(f"Enter 1 to {MOST_MODELS} models.")
    models = tuple(_model(m, i) for i, m in enumerate(rows))
    if len({m.label for m in models}) < len(models):
        raise ChoiceError("Two rows have the same model and machine. Give one a different name.")
    own = raw.get("own_machine") is True
    electricity = _number(raw, "electricity", "Electricity price", 0, 1e4) if own else Fraction(0)
    no_energy = [m.name for m in models if m.energy is None]
    if electricity and no_energy:
        raise ChoiceError(f"Energy per task is missing for {_join(no_energy)}, so electricity cannot be priced.")
    off = {}
    if no_energy:
        off["energy"] = f"The energy limit is off. Energy per task is missing for {_join(no_energy)}."
    if len({m.machine for m in models}) > 1 or (len(models) > 1 and not models[0].machine):
        off["hours"] = "The machine-hours limit is off. An hour only compares models on the same kind of machine."
    elif no_time := [m.name for m in models if m.seconds is None]:
        off["hours"] = f"The machine-hours limit is off. Machine time is missing for {_join(no_time)}."
    given = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    names = {"tasks": "Tasks per day", "energy": "Energy limit", "budget": "Budget", "hours": "Machine-hours limit"}
    limits = {k: _number(given, k, names[k], 0, 1e12, optional=True) for k in LIMITS if k not in off}
    return Choice(models, _number(raw, "expert_hours", "Expert hours") * _number(raw, "wage", "Hourly wage"),
                  _number(raw, "scale", "Value of a success", 0, 1e6), _number(raw, "review", "Review cost", 0, 1e9),
                  _number(raw, "missed", "Cost of a missed failure", 0, 1e9), electricity, own,
                  {k: x for k, x in limits.items() if x is not None}, off)


# What would change the answer. For the best corner, find the nearest value of one input at which it stops being best.

@dataclass(frozen=True, slots=True)
class Knob:
    """One input that can move."""
    key: str
    label: str
    unit: str
    now: Fraction
    most: Fraction | None = None

    def at(self, c: Choice, t: Fraction) -> Choice:
        kind, _, which = self.key.partition(":")
        if kind == "limit":
            return replace(c, limits={**c.limits, which: t})
        if kind == "all":
            return replace(c, **{which: t})
        what, j = kind, int(which)
        return replace(c, models=tuple(replace(m, **{what: t}) if i == j else m for i, m in enumerate(c.models)))


def knobs(c: Choice) -> list[Knob]:
    units = {"tasks": ("Tasks per day", "tasks"), "energy": ("Energy limit per day", "MJ"), "budget": ("Budget per day", "$"),
             "hours": ("Machine-hours per day", "h")}
    out = [Knob(f"limit:{k}", *units[k], x) for k, x in c.limits.items()]
    out += [Knob("all:scale", "Value of a success", "x", c.scale), Knob("all:review", "Review cost per task", "$", c.review)]
    if any(m.success is not None for m in c.models):
        out.append(Knob("all:missed", "Cost of a missed failure", "$", c.missed))
    if c.own and all(m.energy is not None for m in c.models):
        out.append(Knob("all:electricity", "Electricity price", "$/kWh", c.electricity))
    for j, m in enumerate(c.models):
        if c.net(m) > 0:
            out.append(Knob(f"boost:{j}", f"{m.label}: net value per task", "x", m.boost))
        if m.success is not None:
            out.append(Knob(f"success:{j}", f"{m.label}: success rate", "share", m.success, Fraction(1)))
        out.append(Knob(f"cost:{j}", f"{m.label}: cost per task", "$", m.cost))
        if m.energy is not None and ("energy" in c.limits or c.electricity):
            out.append(Knob(f"energy:{j}", f"{m.label}: energy per task", "MJ", m.energy))
        if "hours" in c.limits:
            out.append(Knob(f"seconds:{j}", f"{m.label}: machine time per task", "s", m.seconds))
    return out


def _conditions(c: Choice, some: tuple, tight: tuple) -> list[Fraction] | None:
    """Times the determinant: amounts, limits left over, worth of each limit, and how far unused models fall short.

    The corner is allowed and best while all have the sign of the determinant, which comes last. Each is a polynomial
    of degree 2 or less in any one input.
    """
    net, use, cap = c.problem()
    integral = lambda rows: [_whole_numbers(row) for row in rows]
    if not some:
        return [*(-x for x in net), *cap, Fraction(1)]
    square = [[use[r][j] for j in some] + [cap[r]] for r in tight]
    flipped = [[use[r][j] for r in tight] + [net[j]] for j in some]
    got, dual = _linear(integral(square)), _linear(integral(flipped))
    if got is None or dual is None:
        return None
    det = Fraction(1)
    scales = [lcm(*(x.denominator for x in row)) for row in square]
    for s in scales:
        det /= s
    det *= got[1]
    x = [Fraction(top, got[1]) for top in got[0]]
    y = [Fraction(top, dual[1]) for top in dual[0]]
    slack = [cap[r] - sum(use[r][j] * a for j, a in zip(some, x)) for r in range(len(cap)) if r not in tight]
    short = [sum(use[r][j] * b for r, b in zip(tight, y)) - net[j] for j in range(len(net)) if j not in some]
    return [a * det for a in (*x, *slack, *y, *short)] + [det]


def _best_corner(c: Choice) -> tuple[tuple, tuple]:
    """The corner that is best and stays best when an input moves a little, as (models, limits)."""
    net, use, cap = c.problem()
    rows = [_whole_numbers([*u, x]) for u, x in zip(use, cap)]
    x, _, limits, only, alone = _simplex(_whole_numbers(net), rows)
    if only and alone:       # no other corner is as good, and nothing sits exactly on the edge
        return tuple(j for j, a in enumerate(x) if a), tuple(limits)
    best = solve(net, use, cap)[0]
    for some, tight, tops, det in corners([row[:-1] for row in rows], [row[-1] for row in rows], len(net)):
        if sum((net[j] * x for j, x in zip(some, tops)), Fraction(0)) == best * det:
            *got, sign = _conditions(c, some, tight)
            if all(x * sign >= 0 for x in got):
                return some, tight
    raise AssertionError("every bounded problem has such a corner")


def _roots(points: list[tuple[Fraction, Fraction]]) -> list[Fraction]:
    """Where a polynomial of degree 2 or less through three points is zero."""
    (p, u), (q, v), (r, w) = points
    first, second = (v - u) / (q - p), (w - v) / (r - q)
    a = (second - first) / (r - p)
    b = first - a * (p + q)
    k = u - a * p * p - b * p
    if a == 0:
        return [-k / b] if b else []
    inside = b * b - 4 * a * k
    if inside < 0:
        return []
    root = Fraction(sqrt(inside))
    return [(-b - root) / (2 * a), (-b + root) / (2 * a)]


def switch(c: Choice, knob: Knob, up: bool) -> tuple[Fraction, frozenset[int]] | None:
    """The nearest value of an input, above or below, past which other models get tasks. With the new answer."""
    answer, sign, t = c.used(), 1 if up else -1, knob.now
    if not up and t <= 0 or up and knob.most is not None and t >= knob.most:
        return None
    for _ in range(40):
        near = t + sign * (abs(t) or Fraction(1)) / 10**9
        try:
            here = knob.at(c, near)
            if here.used() != answer:
                return t, here.used()
            corner = _best_corner(here)
        except ChoiceError:       # nothing limits the tasks any more
            return None
        points, step = [], (abs(t) or Fraction(1)) / 97
        for i in range(12):
            at = near + sign * i * step
            got = _conditions(knob.at(c, at), *corner) if at >= 0 else None
            if got is not None:
                points.append((at, got))
            if len(points) == 3:
                break
        if len(points) < 3:
            points = [(near + i * step, _conditions(knob.at(c, near + i * step), *corner)) for i in range(3)]
        found = [x for k in range(len(points[0][1])) for x in _roots([(at, got[k]) for at, got in points])]
        ahead = [x for x in found if (x - near) * sign > 0 and x >= 0 and (knob.most is None or x <= knob.most)]
        if not ahead:
            return None
        t = min(ahead, key=lambda x: abs(x - near))
        if t == 0 and not up:
            return None
    return None


def wilson(rate: Fraction, n: int) -> tuple[float, float]:
    """90% range for a success rate measured on n tasks."""
    p, z2 = float(rate), Z90 * Z90
    middle, spread = (p + z2 / (2 * n)) / (1 + z2 / n), Z90 * sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, middle - spread), min(1.0, middle + spread)


# Results in plain data and words

def _join(words: Sequence[str]) -> str:
    return " and ".join(words) if len(words) < 3 else ", ".join(words[:-1]) + " and " + words[-1]


def amount(kind: str, x: Fraction) -> str:
    """A limit in words. Energy is given in kWh, which people pay for, with the paper's MJ beside it."""
    x = float(x)
    short = lambda y: f"{y:,.{0 if y >= 100 or y == round(y) else 1 if y >= 1 else 3}f}"
    if kind == "energy":
        return f"{short(x / float(MJ_PER_KWH))} kWh ({short(x)} MJ)"
    return {"tasks": "{} tasks", "budget": "${}", "hours": "{} machine-hours"}[kind].format(short(x))


def _names(c: Choice, which) -> str:
    return _join([c.models[j].label for j in sorted(which)])


def _tasks(n: int) -> str:
    return f"{n:,} task{'' if n == 1 else 's'}"


def _answer(c: Choice, x: list[Fraction], whole: Whole, spent: list[str], switches: dict) -> tuple[str, str, str]:
    """The headline, in whole tasks: what to do, why, and the nearest limit that changes it. Empty when there is none."""
    names = {"tasks": "tasks", "energy": "energy", "budget": "money", "hours": "machine time"}
    counts, used = whole.counts, frozenset(j for j, a in enumerate(x) if a)
    if not any(counts):
        why = ("No model here is worth more than it costs." if all(n <= 0 for n in c.problem()[0])
               else "A limit is zero, so nothing can run." if not all(c.limits.values()) else "The limits are too small for one task.")
        return "Leave the tasks undone.", why, ""
    rest = [names[k] for k in c.limits if k not in spent]
    why = f"You run out of {_join([names[k] for k in spent])}{' before ' + _join(rest) if rest else ''}." if spent else ""
    picked, left = sorted((j for j, n in enumerate(counts) if n), key=lambda j: -counts[j]), 0
    if "tasks" in c.limits:
        left = floor(c.limits["tasks"]) - sum(counts)
    if len(picked) > 1:
        first = "Split the work: " + _join([f"{_tasks(counts[j])} to {c.models[j].label}" for j in picked])
    elif left:
        first = f"Give {_tasks(counts[picked[0]])} to {c.models[picked[0]].label}"
    else:
        first = f"Use {c.models[picked[0]].label}"
    first += f", and leave {left:,} of {floor(c.limits['tasks']):,} tasks undone." if left else "."
    # A limit with room to spare matters when it shrinks, and a used-up one when it grows. One that sits exactly on a
    # switching point matters on both sides.
    near = []
    for k, cap in c.limits.items():
        if cap and k != "tasks":
            for up in (False, True):
                got = switches[f"limit:{k}"][up]
                if got and (up == (k in spent) or got[0] == cap):
                    near.append((abs(got[0] / cap - 1), k, up, *got))
    if not near:
        return first, why, ""
    _, k, up, at, then = min(near, key=lambda n: n[0])
    new = then - used
    start = f"{'Above' if up else 'Below'} {amount(k, at)} a day, "
    if not then:
        return first, why, start + "leave the tasks undone."
    if new and used <= then:
        verb = "move more" if new & set(picked) else "start moving"
        return first, why, start + f"{verb} tasks to {_names(c, new)}."
    return first, why, start + f"use {'only ' if then < used else ''}{_names(c, then)}."


def _sentences(action: str, why: str, turn: str) -> list[str]:
    """The same answer as running text."""
    if action.startswith("Leave"):
        return [f"{action} {why}"]
    lead = f"{why[:-1]}, so " if why else "Here, "
    return [lead + action[0].lower() + action[1:], *([turn] if turn else [])]


def _assumes(c: Choice, raw: dict) -> str:
    """What the dollar values take for granted, said under the action."""
    out = []
    if any(m.value is not None for m in c.models):
        out.append("Assumes finished work is worth what an expert would be paid to do it, judged on benchmark tasks.")
    if any(m.success is not None for m in c.models):
        hours, wage = raw["expert_hours"], raw["wage"]
        times = f", times {float(c.scale):g}" if c.scale != 1 else ""
        out.append(f"Assumes a success is worth ${float(c.success_value * c.scale):,.2f}: {hours:g} hour{'' if hours == 1 else 's'} "
                   f"of expert time at ${wage:,g} an hour{times}.")
        if (hours, wage) == (EXAMPLE["expert_hours"], EXAMPLE["wage"]):
            out.append("Both are guesses until you enter your own.")
    return " ".join(out)


def _plane(c: Choice, some: tuple, tight: tuple, across: Fraction, down: Fraction) -> tuple[list, list]:
    """Tasks for each model and what is left of each limit at a corner, when tasks are across * u and energy is down * v.

    Each is worked out once as (constant, times u, times v), in whole numbers, since a corner moves in a straight line.
    """
    at = []
    for u, v in ((0, 0), (1, 0), (0, 1)):
        _, use, cap = replace(c, limits={**c.limits, "tasks": across * u, "energy": down * v}).problem()
        x = [Fraction(0)] * len(c.models)
        if some:
            tops, det = _linear([_whole_numbers([*(use[r][j] for j in some), cap[r]]) for r in tight])
            for j, top in zip(some, tops):
                x[j] = Fraction(top, det)
        at.append([*x, *(most - sum(a * b for a, b in zip(row, x)) for row, most in zip(use, cap))])
    lines = [(k, u - k, v - k) for k, u, v in zip(*at)]
    return lines[:len(c.models)], [_whole_numbers(line) for line in lines if any(line)]


def _map(c: Choice) -> dict:
    """The best mix for each number of tasks and energy limit. Other limits stay as they are."""
    if "energy" in c.off:
        return {"cells": None, "why": c.off["energy"]}
    if not c.limits.get("tasks"):
        return {"cells": None, "why": "Enter tasks per day to draw the map."}
    wide, high = MAP_SIZE
    most_tasks = 2 * c.limits["tasks"]
    useful = [m.energy for m in c.models if c.net(m) > 0]
    most_energy = 2 * c.limits["energy"] if c.limits.get("energy") else most_tasks * max(useful, default=0)
    if not most_energy:
        return {"cells": None, "why": "No model here uses energy and is worth running, so there is nothing to draw."}
    across, down = most_tasks / (2 * wide), most_energy / (2 * high)
    cells, known = [], []       # a corner that is best in one cell is best in every cell that allows it
    for row in range(high):
        for col in range(wide):
            u, v = 2 * col + 1, 2 * row + 1
            x = next((x for x, signs in known if all(k + p * u + q * v >= 0 for k, p, q in signs)), None)
            if x is None:
                here = replace(c, limits={**c.limits, "tasks": across * u, "energy": down * v})
                known.append(_plane(c, *_best_corner(here), across, down))
                x = known[-1][0]
            amounts = [k + p * u + q * v if k or p or q else 0 for k, p, q in x]
            cells.append([[j, round(float(a / (across * u)), 4)] for j, a in enumerate(amounts) if a])
    return {"cells": cells, "wide": wide, "high": high, "most_tasks": float(most_tasks), "most_energy": float(most_energy),
            "why": None}


def _whole_view(got: Whole) -> dict:
    share = float(got.gap / got.bound) if got.bound > 0 else 0.0
    # Rounded up, so the claim is never better than what was proved.
    digits = next((d for d in (1, 2) if share >= 10 ** -(d + 2)), 3)
    percent = f"{ceil(share * 100 * 10**digits) / 10**digits:.{digits}f}"
    return {"counts": got.counts, "worth": float(got.worth), "bound": float(got.bound), "gap": float(got.gap), "steps": got.steps,
            "proved": not got.gap,
            "words": "Best possible" if not got.gap else f"Not proved best. Within {percent}% of the best possible"}


def _plain(x: Fraction | None) -> float | None:
    return None if x is None else float(x)


def analyze(raw: dict) -> dict:
    """Everything the page shows, as plain data."""
    c = parse(raw)
    net, use, cap = c.problem()
    total, x = solve(net, use, cap)
    limits = list(c.limits)
    whole = whole_tasks(net, use, cap)
    rows = [[*u, 0] for u in use]
    flex = {k: {"below": switch(c, k, False), "above": switch(c, k, True), "knob": k} for k in knobs(c)}
    switches = {k.key: (f["below"], f["above"]) for k, f in flex.items()}
    percent = _number(raw, "percent", "Percentage", 0, 100) / 100

    table, spent = [], []
    for r, k in enumerate(limits):
        a_little = (cap[r] or Fraction(1)) / 10**9
        more = solve(net, use, [b + a_little if i == r else b for i, b in enumerate(cap)])[0]
        step = _number(raw.get("raise") or {}, k, "Increase", 0, 1e12)
        higher = whole_tasks(net, use, [b + step if i == r else b for i, b in enumerate(cap)])
        after = max(higher.worth, whole.worth)      # what fits now still fits
        split = sum(a * b for a, b in zip(use[r], x))
        now = sum(a * b for a, b in zip(use[r], whole.counts))
        if cap[r] in (split, now):
            spent.append(k)
        table.append({"limit": k, "cap": float(cap[r]), "used": float(split), "whole_used": float(now),
                      "full": cap[r] in (split, now), "worth": float((more - total) / a_little), "step": float(step),
                      "gain": float(after - whole.worth), "gain_exact": not (higher.gap or whole.gap),
                      "gain_low": float(max(after - whole.bound, 0)), "gain_high": float(higher.bound - whole.worth)})

    def end(got):
        return got and {"at": float(got[0]), "use": sorted(got[1]), "words": _names(c, got[1]) if got[1] else "leave the tasks undone"}

    changes = []
    for k, f in flex.items():
        low, high = f["below"], f["above"]
        far = (not low or low[0] < k.now * (1 - percent)) and (not high or high[0] > k.now * (1 + percent))
        changes.append({"key": k.key, "label": k.label, "unit": k.unit, "now": float(k.now), "below": end(low), "above": end(high),
                        "holds": far if k.now else None})

    models, used = [], c.used()
    hours_fair = "hours" not in c.off
    for j, m in enumerate(c.models):
        per = {"task": net[j], "hour": net[j] * 3600 / m.seconds if m.seconds else None, "mj": net[j] / m.energy if m.energy else None}
        sure = None
        if m.tested is not None and m.tested < FEW_TASKS:
            ends = wilson(m.success, m.tested)
            answers = [Knob(f"success:{j}", "", "", m.success).at(c, exact(p)).used() for p in ends]
            sure = {"low": ends[0], "high": ends[1], "tested": m.tested, "holds": all(a == used for a in answers),
                    "then": [_names(c, a) or "nothing" for a in answers]}
        models.append({"label": m.label, "name": m.name, "machine": m.machine, "cost": float(c.cost(m)),
                       "energy_kj": None if m.energy is None else float(m.energy * 1000), "seconds": _plain(m.seconds),
                       "success": _plain(m.success), "per": {k: _plain(v) for k, v in per.items()}, "tasks": float(x[j]),
                       "whole": whole.counts[j],
                       "never": any(_beats(net, rows, i, j) for i in range(len(net))), "range": m.range, "sure": sure})
    best = {}
    for k in ("task", "hour", "mj"):
        got = [m["per"][k] for m in models]
        best[k] = None if None in got or (k == "hour" and not hours_fair) else got.index(max(got))
    notes = list(c.off.values())
    unnamed = [m.name for m in c.models if not m.machine]
    if unnamed:
        notes.append(f"Name the machine for {_join(unnamed)}. Results belong to a model on a machine.")
    if any(m.value is not None for m in c.models):
        notes.append("The cost of a missed failure is off for published rows. They give a value per task, not a success rate.")
    action, why, turn = _answer(c, x, whole, spent, switches)
    return {"answer": _sentences(action, why, turn), "action": action, "assumes": _assumes(c, raw), "why": why, "turn": turn,
            "models": models, "best": best, "total": float(total),
            "tasks": float(sum(x)), "spent": spent, "whole": _whole_view(whole),
            "undone": float(cap[limits.index("tasks")] - sum(x)) if "tasks" in limits else None,
            "limits": table, "changes": changes, "percent": float(percent * 100), "map": _map(c), "notes": notes, "off": c.off}
