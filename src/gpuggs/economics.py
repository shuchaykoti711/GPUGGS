"""What each option costs and what it is worth. Formulas and check values are in docs/math.md.

Money is in dollars per month. A month is 730 hours.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from math import floor, isfinite

MONTH_HOURS = 730
WAGE = 100                              # dollars for an hour of staff time
# Guesses, not measurements: staff hours to set a fix up once, and hours a month to keep it going.
STAFF_HOURS = {"backfill": (8, 1), "limits": (16, 4), "idle": (24, 8), "share": (40, 8), "small": (40, 4)}
ENOUGH = .9    # a fix that needs no new hardware leads when it gets this share of the best gain. A scenario may set its own
MARGIN = .95   # default safety cutoff: an option this busy or more is never recommended. A scenario may set its own


def monthly_payment(present_cost: float, rate: float, years: int) -> float:
    """Equal monthly payments worth present_cost today at a yearly discount rate."""
    if years < 1 or int(years) != years:
        raise ValueError("years must be a positive whole number")
    if rate < 0:
        raise ValueError("the discount rate cannot be negative")
    q = (1 + rate) ** (1 / 12) - 1
    return present_cost * q / (1 - (1 + q) ** (-12 * years)) if q > 0 else present_cost / (12 * years)


def ownership_cost(price: float, resale: float, yearly: float, rate: float, years: int) -> float:
    """Monthly cost of owning one GPU. Resale already covers depreciation, so do not subtract it again."""
    if price < 0 or yearly < 0 or not 0 <= resale <= price:
        raise ValueError("need price >= 0, yearly cost >= 0 and resale between 0 and the price")
    monthly_payment(0, rate, years)  # validates rate and years
    present = price - resale / (1 + rate) ** years + sum(yearly / (1 + rate) ** (t - .5) for t in range(1, int(years) + 1))
    return monthly_payment(present, rate, years)


def engineering_cost(hours: float, wage: float, rate: float, years: int, other: float = 0) -> float:
    """other is any one-time cost besides the hours, such as licenses or test runs."""
    if hours < 0 or wage < 0 or other < 0:
        raise ValueError("engineering hours, wage and other costs cannot be negative")
    return monthly_payment(hours * wage + other, rate, years)


def staff_cost(setup: float, monthly: float, wage: float, rate: float, years: int) -> float:
    """Hours to set something up, spread over the years a GPU is kept, plus hours a month."""
    return engineering_cost(setup, wage, rate, years) + monthly * wage


def staff_prices(given: Mapping | None) -> tuple[float, dict[str, tuple[float, float]]]:
    """The hourly rate and the hours for each fix. What is left out keeps its default."""
    given = given or {}

    def number(x, what):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x) or not 0 <= x <= 1e5:
            raise ValueError(f"{what} must be a number from 0 to 100000.")
        return x

    if not isinstance(given, Mapping) or not isinstance(given.get("hours") or {}, Mapping):
        raise ValueError("Staff prices must be an object with wage and hours.")
    wage, hours = given.get("wage"), dict(STAFF_HOURS)
    for key, pair in (given.get("hours") or {}).items():
        if key not in STAFF_HOURS or not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(f"Unknown staff hours for {key!r}.")
        hours[key] = tuple(number(x, "Staff hours") for x in pair)
    return WAGE if wage is None else number(wage, "The hourly rate"), hours


def measured_speedup(runs: Sequence[tuple[float, float]]) -> float:
    """Total time before over total time after, rounded down to two decimals.

    Totals, not the average of the ratios: the simulation divides every runtime by one number, and only the ratio
    of totals keeps the hours saved on these jobs right.
    """
    if not runs or any(not (before > 0 and after > 0) for before, after in runs):
        raise ValueError("measured runtimes must be above 0, before and after")
    speedup = floor(sum(b for b, _ in runs) / sum(a for _, a in runs) * 100 + 1e-9) / 100
    if speedup <= 1:
        raise ValueError("the measured jobs are less than 1% faster in total, so there is no speedup to compare")
    return speedup


@dataclass(frozen=True, slots=True)
class Cloud:
    price: float          # dollars per GPU-hour
    fee: float = 0        # dollars per job sent to cloud
    provision: float = 600  # seconds
    max_gpus: int | None = None  # most in use at once. None is unlimited
    speed: float = 1        # runtime there is the local runtime divided by this

    def __post_init__(self) -> None:
        if self.price < 0 or self.fee < 0 or self.provision < 0:
            raise ValueError("cloud price, fee and start-up time cannot be negative")


KINDS = ("keep", "buy", "rent", "commit", "reschedule", "optimize")


@dataclass(frozen=True, slots=True)
class Option:
    """One thing the lab could do. Only the fields for its kind matter."""
    kind: str
    add_gpus: int = 0     # bought, or rented for good
    max_wait_h: float = 0
    policy: str = "easy"
    speedup: float = 1
    share: float = 1      # share of jobs the speedup reaches
    hours: float = 0      # engineering hours, once
    monthly: float = 0    # staff hours a month after that, for reschedule
    wage: float = 0
    other: float = 0      # one-time costs besides the hours
    price: float = 0      # dollars per GPU-hour of a committed rental, paid for every hour
    months: int = 0       # how long that rental lasts
    measured: tuple[tuple[float, float], ...] = ()   # hours before and after, where speedup comes from if given

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown option {self.kind!r}; choose from {', '.join(KINDS)}")
        if self.kind == "buy" and (self.add_gpus < 1 or int(self.add_gpus) != self.add_gpus):
            raise ValueError("buy needs a positive whole number of GPUs")
        if self.kind == "commit" and (self.add_gpus < 1 or int(self.add_gpus) != self.add_gpus or self.months < 1
                                      or int(self.months) != self.months or self.price < 0):
            raise ValueError("a committed rental needs whole numbers of GPUs and months, and a price of 0 or more")
        if self.kind == "rent" and self.max_wait_h < 0:
            raise ValueError("rent needs a waiting limit of 0 hours or more")
        if self.kind == "reschedule" and self.policy != "easy":
            raise ValueError("the only policy to switch to is easy; hindsight policies are not options")
        if self.kind == "optimize" and not (self.speedup > 1 and 0 < self.share <= 1 and min(self.hours, self.wage, self.other) >= 0):
            raise ValueError("optimize needs speedup above 1, share above 0 and up to 1, and hours, wage and other costs of 0 or more")

    @property
    def label(self) -> str:
        if self.kind == "buy":
            return f"Buy {self.add_gpus} GPU{'s' if self.add_gpus > 1 else ''}"
        if self.kind == "rent":
            return f"Rent after {self.max_wait_h:g} h"
        if self.kind == "commit":
            return (f"Commit to {self.add_gpus} GPU{'s' if self.add_gpus > 1 else ''} "
                    f"for {self.months} month{'s' if self.months > 1 else ''}")
        if self.kind == "optimize":
            return f"Optimize code {self.speedup:g}x" + (f" ({self.share:.0%} of jobs)" if self.share < 1 else "")
        return "Switch to backfill" if self.kind == "reschedule" else "Keep current pool"

    @property
    def guessed(self) -> bool:
        """A speedup nobody has measured. It is priced and listed, and never the answer."""
        return self.kind == "optimize" and not self.measured

    @property
    def physics(self) -> tuple:
        """What the simulation depends on. Options that differ only in money share results."""
        return {"keep": ("keep",), "buy": ("buy", self.add_gpus),
                "commit": ("buy", self.add_gpus), "rent": ("rent", self.max_wait_h),
                "reschedule": ("reschedule",), "optimize": ("optimize", self.speedup, self.share)}[self.kind]

    def monthly_cash(self, *, gpu_month: float, cloud: Cloud, cloud_gpu_hours: float, cloud_jobs: float,
                     rate: float, years: int) -> float:
        if self.kind == "buy":
            return self.add_gpus * gpu_month
        if self.kind == "commit":
            return self.add_gpus * self.price * MONTH_HOURS
        if self.kind == "rent":
            return cloud.price * cloud_gpu_hours + cloud.fee * cloud_jobs
        if self.kind == "optimize":
            return engineering_cost(self.hours, self.wage, rate, years, self.other)
        if self.kind == "reschedule":
            return staff_cost(self.hours, self.monthly, self.wage, rate, years)
        return 0.0


def net_benefit(v: float, tau_now: float, tau_option: float, jobs_now: float, jobs_option: float, cash: float) -> float:
    """v is dollars per job-hour of earlier results. Extra jobs count half (rule of a half)."""
    return v * (tau_now - tau_option) * (jobs_now + jobs_option) / 2 - cash


def carries(load: float, margin: float = MARGIN) -> bool:
    return load < margin


def level(load: float, margin: float = MARGIN) -> str:
    """normal below the cutoff. tight up to 100%. over: the queue keeps growing."""
    return "normal" if load < margin else "tight" if load < 1 else "over"


def percent(margin: float) -> str:
    return f"{margin * 100:g}%"


def busy(load: float, margin: float = MARGIN) -> str:
    """A load in percent that never rounds up into the next level."""
    edge = next((x for x in (margin, 1) if x - .005 <= load < x), None)
    return f"just under {percent(edge)}" if edge else f"{load:.0%}"


def best_by_net_benefit(options: Mapping[str, tuple[float, float]], margin: float = MARGIN) -> str | None:
    """Highest value among options that carry the demand. Input: name to (value, load). Ties go to the first."""
    able = {k: value for k, (value, load) in options.items() if carries(load, margin)}
    return max(able, key=able.get) if able else None


def leading(options: Mapping[str, tuple[float, float]], in_house: Collection[str], enough: float = ENOUGH) -> str | None:
    """The cheapest option that needs no new hardware and gets at least enough of the best gain, else the best one.

    options holds what can be used: name to (gain, cost). in_house names the ones that need no new hardware.
    """
    best = max(options, key=lambda k: options[k][0], default=None)
    if best is None or options[best][0] <= 0:
        return best
    good = [k for k in in_house if k in options and options[k][0] >= enough * options[best][0]]
    return min(good, key=lambda k: options[k][1], default=best)


def max_regret(values: Mapping[str, Sequence[float]]) -> dict[str, float]:
    """Largest gap to the best option over the scenarios. The baseline cancels out."""
    top = [max(column) for column in zip(*values.values())]
    return {k: max(t - x for t, x in zip(top, row)) for k, row in values.items()}


def commit_above(committed: float, hourly: float) -> float | None:
    """The share of the time a committed GPU must be used to beat paying by the hour. None when hourly costs nothing."""
    return committed / hourly if hourly > 0 else None


def own_gpu(share_of_time_needed: float, owned_hour: float, cloud_hour: float) -> bool:
    """Quick rule with no waiting and instant cloud. A sanity check for tests, not for the app."""
    return share_of_time_needed > owned_hour / cloud_hour
