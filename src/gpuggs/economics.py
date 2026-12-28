"""What each option costs and what it is worth. Formulas and check values are in docs/math.md.

Money is in dollars per month. A month is 730 hours.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

MONTH_HOURS = 730
MARGIN = .95   # chosen safety margin: an option this busy or more is never recommended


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


def engineering_cost(hours: float, wage: float, rate: float, years: int) -> float:
    if hours < 0 or wage < 0:
        raise ValueError("engineering hours and wage cannot be negative")
    return monthly_payment(hours * wage, rate, years)


@dataclass(frozen=True, slots=True)
class Cloud:
    price: float          # dollars per GPU-hour
    fee: float = 0        # dollars per job sent to cloud
    provision: float = 600  # seconds

    def __post_init__(self) -> None:
        if self.price < 0 or self.fee < 0 or self.provision < 0:
            raise ValueError("cloud price, fee and start-up time cannot be negative")


KINDS = ("keep", "buy", "rent", "reschedule", "optimize")


@dataclass(frozen=True, slots=True)
class Option:
    """One thing the lab could do. Only the fields for its kind matter."""
    kind: str
    add_gpus: int = 0
    max_wait_h: float = 0
    policy: str = "easy"
    speedup: float = 1
    share: float = 1      # share of jobs the speedup reaches
    hours: float = 0      # engineering hours, once
    wage: float = 0

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown option {self.kind!r}; choose from {', '.join(KINDS)}")
        if self.kind == "buy" and (self.add_gpus < 1 or int(self.add_gpus) != self.add_gpus):
            raise ValueError("buy needs a positive whole number of GPUs")
        if self.kind == "rent" and self.max_wait_h < 0:
            raise ValueError("rent needs a waiting limit of 0 hours or more")
        if self.kind == "reschedule" and self.policy != "easy":
            raise ValueError("the only policy to switch to is easy; hindsight policies are not options")
        if self.kind == "optimize" and not (self.speedup > 1 and 0 < self.share <= 1 and self.hours >= 0 and self.wage >= 0):
            raise ValueError("optimize needs speedup above 1, share above 0 and up to 1, and hours and wage of 0 or more")

    @property
    def label(self) -> str:
        if self.kind == "buy":
            return f"Buy {self.add_gpus} GPU{'s' if self.add_gpus > 1 else ''}"
        if self.kind == "rent":
            return f"Rent after {self.max_wait_h:g} h"
        if self.kind == "optimize":
            return f"Optimize code {self.speedup:g}x" + (f" ({self.share:.0%} of jobs)" if self.share < 1 else "")
        return "Switch to backfill" if self.kind == "reschedule" else "Keep current pool"

    @property
    def physics(self) -> tuple:
        """What the simulation depends on. Options that differ only in money share results."""
        return {"keep": ("keep",), "buy": ("buy", self.add_gpus), "rent": ("rent", self.max_wait_h),
                "reschedule": ("reschedule",), "optimize": ("optimize", self.speedup, self.share)}[self.kind]

    def monthly_cash(self, *, gpu_month: float, cloud: Cloud, cloud_gpu_hours: float, cloud_jobs: float,
                     rate: float, years: int) -> float:
        if self.kind == "buy":
            return self.add_gpus * gpu_month
        if self.kind == "rent":
            return cloud.price * cloud_gpu_hours + cloud.fee * cloud_jobs
        if self.kind == "optimize":
            return engineering_cost(self.hours, self.wage, rate, years)
        return 0.0


def net_benefit(v: float, tau_now: float, tau_option: float, jobs_now: float, jobs_option: float, cash: float) -> float:
    """v is dollars per job-hour of earlier results. Extra jobs count half (rule of a half)."""
    return v * (tau_now - tau_option) * (jobs_now + jobs_option) / 2 - cash


def carries(load: float) -> bool:
    return load < MARGIN


def level(load: float) -> str:
    """normal below 95% busy. tight up to 100%: very long waits, little headroom. over: the queue keeps growing."""
    return "normal" if load < MARGIN else "tight" if load < 1 else "over"


def busy(load: float) -> str:
    """A load in percent that never rounds up into the next level."""
    edge = next((x for x in (MARGIN, 1) if x - .005 <= load < x), None)
    return f"just under {edge:.0%}" if edge else f"{load:.0%}"


def best_by_net_benefit(options: Mapping[str, tuple[float, float]]) -> str | None:
    """Highest value among options that carry the demand. Input: name to (value, load). Ties go to the first."""
    able = {k: value for k, (value, load) in options.items() if carries(load)}
    return max(able, key=able.get) if able else None


def max_regret(values: Mapping[str, Sequence[float]]) -> dict[str, float]:
    """Largest gap to the best option over the scenarios. The baseline cancels out."""
    top = [max(column) for column in zip(*values.values())]
    return {k: max(t - x for t, x in zip(top, row)) for k, row in values.items()}


def own_gpu(share_of_time_needed: float, owned_hour: float, cloud_hour: float) -> bool:
    """Quick rule with no waiting and instant cloud. A sanity check for tests, not for the app."""
    return share_of_time_needed > owned_hour / cloud_hour
