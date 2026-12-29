"""Simulate every option under every demand scenario, then price the stored outcomes.

Simulation and pricing are separate. `Study.steps` runs simulations and keeps a few totals per
replicate. `Study.price` is arithmetic on those totals, so a new value of an hour, price or wage
never needs a new simulation.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from math import ceil, floor
from random import Random
from typing import NamedTuple

from .demand import HOUR, WEEK, bootstrap_weeks, layered, scale, speed_up
from .economics import (
    MARGIN,
    MONTH_HOURS,
    Option,
    best_by_net_benefit,
    carries,
    commit_above,
    leading,
    level,
    max_regret,
    net_benefit,
    ownership_cost,
    percent,
)
from .engine import Overflow, Result, simulate
from .job import Job
from .metrics import percentile
from .scenario import Scenario
from .synthetic import generate

MONTHS, WARM_UP = 12, 2
BEGIN = WARM_UP * MONTH_HOURS * HOUR               # jobs submitted earlier are not scored
HORIZON = (WARM_UP + MONTHS) * MONTH_HOURS * HOUR
FIRST_BATCH = 10                                   # replicates shown first, also used to solve induced demand
MARGINAL_GPUS = 8
MAX_RESPONSE = 3.0                                 # largest induced demand generated, times external demand
BISECTIONS = 8


@dataclass(frozen=True, slots=True)
class Log:
    """An imported workload, ready to simulate."""
    jobs: tuple[Job, ...]
    origin: float      # start of the first full week
    weeks: int


class Outcome(NamedTuple):
    """Totals per month over the scored jobs of one replicate. Hours unless noted."""
    jobs: float            # count
    wait: float
    runtime: float
    cloud_gpu_hours: float
    cloud_jobs: float      # count
    local_gpu_hours: float
    user_wait: float       # each hour once per user with at least one job waiting

    @property
    def turnaround(self) -> float:
        return self.wait + self.runtime

    @property
    def tau(self) -> float:
        return self.turnaround / self.jobs if self.jobs else 0.0


def user_queue_hours(intervals: Sequence[tuple[str | None, float, float]]) -> float:
    """Length of time each user had something waiting, summed over users. Input: (user, submit, start)."""
    total, reach = 0.0, {}
    for user, begin, end in sorted(intervals, key=lambda x: x[1]):
        begin = max(begin, reach.get(user, begin))
        if end > begin:
            total += end - begin
            reach[user] = end
    return total


class Study:
    def __init__(self, scenario: Scenario, log: Log | None = None):
        if scenario.imported and log is None:
            raise ValueError("this scenario needs an imported log")
        if scenario.imported and log.weeks < 1:
            raise ValueError("The log covers less than one full week. Export at least 4 weeks.")
        self.scenario, self.log = scenario, log if scenario.imported else None
        self.outcomes: dict[tuple, Outcome] = {}
        self.responses: dict[tuple, tuple[float, bool]] = {}
        self.simulations = 0
        self._layers: dict[int, dict] = {}      # replicate -> its base jobs
        self._scaled: tuple = (None, None)

    def update(self, scenario: Scenario, log: Log | None = None) -> Study:
        """The study for a changed scenario. Keeps simulations when only money changed."""
        new = Study(scenario, log)
        if scenario.physics == self.scenario.physics and new.log is self.log:
            new.outcomes, new.responses = self.outcomes, self.responses
        return new

    # Simulation

    def expected_load(self, physics: tuple, demand: float) -> float:
        """Long-run GPU-hours asked of the owned pool per GPU-hour available, before anything goes to cloud."""
        s = self.scenario
        if self.log is None:
            load = s.workload.load
        else:
            end = self.log.origin + self.log.weeks * WEEK
            work = sum(j.gpus * j.runtime for j in self.log.jobs if self.log.origin <= j.submit < end)
            load = work / (self.log.weeks * WEEK * s.gpus)
        load *= demand
        if physics[0] == "buy":
            load *= s.gpus / (s.gpus + physics[1])
        if physics[0] == "optimize":
            _, speedup, share = physics
            load *= 1 - share + share / speedup
        return load

    def least_load(self, physics: tuple, demand: float) -> float:
        """What is left for the owned pool in the long run if a limited cloud never rests."""
        load, cloud = self.expected_load(physics, demand), self.scenario.cloud
        return load if physics[0] != "rent" or cloud.max_gpus is None else load - cloud.max_gpus * cloud.speed / self.scenario.gpus

    def hopeless(self, physics: tuple, demand: float) -> bool:
        """At a load of 1 or more after all the cloud can take, the queue never settles, so there is nothing to simulate."""
        if physics[0] == "rent" and self.scenario.cloud.max_gpus is None:
            return False
        return self.least_load(physics, demand) >= 1

    def _layer(self, r: int, k: int, faster: tuple | None) -> list[Job]:
        """Base jobs of replicate r. Layers above 0 exist only for synthetic workloads."""
        s = self.scenario
        if r not in self._layers:
            # Solving induced demand visits the first replicates over and over, so keep them all. Otherwise the last is enough.
            if not (s.elasticity and r < FIRST_BATCH):
                self._layers.clear()
            self._layers[r] = {}
        kept = self._layers[r]
        if (k, None) not in kept:
            if self.log is None:
                seed = s.seed * 1000 + r if k == 0 else f"{s.seed}:{r}:{k}"
                kept[k, None] = generate(replace(s.workload, days=HORIZON / 86400), seed)
            else:
                kept[k, None] = bootstrap_weeks(self.log.jobs, self.log.origin, self.log.weeks, Random(f"weeks:{s.seed}:{r}"), HORIZON)
        if (k, faster) not in kept:   # before scaling, so the same jobs are fast in every demand scenario
            kept[k, faster] = speed_up(kept[k, None], *faster[1:], f"{s.seed}:{r}:{k}")
        return kept[k, faster]

    def _jobs(self, physics: tuple, demand: float, r: int) -> list[Job]:
        faster = physics if physics[0] == "optimize" else None
        if self._scaled[0] != (r, demand, faster):
            seed = f"{self.scenario.seed}:{r}"
            if self.log is None:
                jobs = layered(lambda k: self._layer(r, k, faster), demand, seed)
            else:
                jobs = scale(self._layer(r, 0, faster), demand, seed, HORIZON)
            self._scaled = ((r, demand, faster), jobs)
        return self._scaled[1]

    def play(self, physics: tuple, jobs: list[Job]) -> Result:
        """Run jobs through the pool as the option changes it."""
        s = self.scenario
        return simulate(jobs, s.gpus + (physics[1] if physics[0] == "buy" else 0), "easy" if physics[0] == "reschedule" else s.policy,
                        Overflow(physics[1] * HOUR, s.cloud.provision, s.cloud.max_gpus, s.cloud.speed)
                        if physics[0] == "rent" else None)

    def outcome(self, physics: tuple, demand: float, r: int) -> Outcome:
        """Totals for one replicate, simulated once and remembered."""
        demand = round(demand, 6)
        key = (physics, demand, r)
        if key not in self.outcomes:
            self.outcomes[key] = self._total(self.play(physics, self._jobs(physics, demand, r)))
            self.simulations += 1
        return self.outcomes[key]

    @staticmethod
    def _total(result) -> Outcome:
        jobs = wait = runtime = cloud_gpu = cloud_jobs = local_gpu = 0
        waiting = []
        for job, start, cloud, ran in zip(result.jobs, result.starts, result.cloud, result.runtimes):
            if job.submit < BEGIN:
                continue
            jobs += 1
            wait += start - job.submit
            runtime += ran
            if cloud:
                cloud_gpu += job.gpus * ran
                cloud_jobs += 1
            else:
                local_gpu += job.gpus * job.runtime
            if start > job.submit:
                waiting.append((job.user, job.submit, start))
        per = HOUR * MONTHS
        return Outcome(jobs / MONTHS, wait / per, runtime / per, cloud_gpu / per, cloud_jobs / MONTHS, local_gpu / per,
                       user_queue_hours(waiting) / per)

    def _solved(self, physics: tuple, demand: float) -> bool:
        """Whether induced demand is known, or does not apply."""
        s = self.scenario
        return (not s.elasticity or physics == ("keep",) or self.hopeless(("keep",), demand)
                or (physics, demand, s.elasticity, min(FIRST_BATCH, s.replicates)) in self.responses)

    def _solve(self, physics: tuple, demand: float) -> Iterator[None]:
        """Find the demand multiplier at which extra jobs and shorter turnaround agree. Yields after each simulation."""
        e, reps = self.scenario.elasticity, min(FIRST_BATCH, self.scenario.replicates)
        key = (physics, demand, e, reps)
        if self._solved(physics, demand):
            return

        def tau(p, m):
            got = []
            for r in range(reps):
                known = self.simulations
                got.append(self.outcome(p, m, r))
                if self.simulations > known:
                    yield
            return sum(o.turnaround for o in got) / sum(o.jobs for o in got)

        def wants_more(x):
            if self.hopeless(physics, demand * x):
                return False
            return ((yield from tau(physics, demand * x)) / now) ** -e > x

        now = yield from tau(("keep",), demand)
        if (yield from wants_more(MAX_RESPONSE)):
            self.responses[key] = (MAX_RESPONSE, True)
            return
        low, high = 1.0, MAX_RESPONSE
        for _ in range(BISECTIONS):
            mid = (low + high) / 2
            low, high = (mid, high) if (yield from wants_more(mid)) else (low, mid)
        self.responses[key] = (low, False)

    def _cells(self, marginal: float | None) -> list[tuple]:
        """Every (physics, demand) to simulate."""
        cells = []
        for d in self.scenario.demand:
            for o in self.scenario.options:
                m = d.multiplier * self._known_response(o.physics, d.multiplier)[0]
                if not self.hopeless(o.physics, m):
                    cells.append((o.physics, m))
        if marginal is not None:
            cells += [(p, marginal) for p in self._marginal_physics() if not self.hopeless(p, marginal)]
        cells = list(dict.fromkeys((p, round(m, 6)) for p, m in cells))
        return sorted(cells, key=lambda c: (c[1], c[0][0] == "optimize"))      # share scaled jobs between neighbours

    def _pairs(self) -> list[tuple]:
        return [(o.physics, d.multiplier) for d in self.scenario.demand for o in self.scenario.options]

    # Tasks are independent of each other, so several studies can share them. Solve first, then replicate.

    def tasks(self, replicates: int, marginal: float | None = None) -> list[tuple[str, int]]:
        """What is left: induced demand to solve if any, else replicates to simulate."""
        unsolved = [("solve", i) for i, pair in enumerate(self._pairs()) if not self._solved(*pair)]
        if unsolved:
            return unsolved
        cells = self._cells(marginal)
        return [("replicate", r) for r in range(min(replicates, self.scenario.replicates))
                if any((p, m, r) not in self.outcomes for p, m in cells)]

    def run_task(self, kind: str, n: int, marginal: float | None = None) -> Iterator[tuple[int, int]]:
        """One task, in steps like `steps`. The number of simulations in a solve is an upper bound."""
        if kind == "solve":
            most = (BISECTIONS + 2) * min(FIRST_BATCH, self.scenario.replicates)
            for i, _ in enumerate(self._solve(*self._pairs()[n])):
                yield i + 1, most
            return
        todo = [(p, m) for p, m in self._cells(marginal) if (p, m, n) not in self.outcomes]
        for i, (physics, demand) in enumerate(todo):
            self.outcome(physics, demand, n)
            yield i + 1, len(todo)

    def results_of(self, kind: str, n: int) -> tuple[dict, dict]:
        """Outcomes and responses to hand to another study after a task."""
        if kind == "solve":
            physics, demand = self._pairs()[n]
            return ({k: o for k, o in self.outcomes.items() if k[0] == physics},
                    {k: x for k, x in self.responses.items() if k[:2] == (physics, demand)})
        return {k: o for k, o in self.outcomes.items() if k[2] == n}, {}

    def steps(self, replicates: int | None = None, marginal: float | None = None) -> Iterator[tuple[int, int]]:
        """Run what is missing, one simulation at a time. Yields (done, total) so callers can stop or report.

        marginal is a demand multiplier for which to add 1 to 8 GPUs one by one. Solving induced
        demand has an unknown number of simulations, so it counts as the first half of the work.
        """
        n = min(replicates or self.scenario.replicates, self.scenario.replicates)
        pairs, solved = self._pairs(), False
        for i, (physics, demand) in enumerate(pairs):
            for _ in self._solve(physics, demand):
                solved = True
                yield i, 2 * len(pairs)
        cells = self._cells(marginal)
        todo = [(p, m, r) for r in range(n) for p, m in cells if (p, m, r) not in self.outcomes]
        before = len(todo) if solved else 0
        for i, (physics, demand, r) in enumerate(todo):
            self.outcome(physics, demand, r)
            yield before + i + 1, before + len(todo)

    def run(self, replicates: int | None = None, marginal: float | None = None) -> Study:
        for _ in self.steps(replicates, marginal):
            pass
        return self

    @staticmethod
    def _marginal_physics() -> list[tuple]:
        return [("keep",), *(("buy", k) for k in range(1, MARGINAL_GPUS + 1))]

    # Pricing. Nothing below runs a simulation.

    def _stored(self, physics: tuple, demand: float) -> list[Outcome]:
        out, m = [], round(demand, 6)
        while len(out) < self.scenario.replicates and (physics, m, len(out)) in self.outcomes:
            out.append(self.outcomes[physics, m, len(out)])
        return out

    def _known_response(self, physics: tuple, demand: float) -> tuple[float, bool]:
        s = self.scenario
        return self.responses.get((physics, demand, s.elasticity, min(FIRST_BATCH, s.replicates)), (1.0, False))

    def ready(self) -> int:
        """Replicates finished for every option and scenario. Results use only these, so all share the same samples."""
        counts = []
        for d in self.scenario.demand:
            for o in self.scenario.options:
                if not self._solved(o.physics, d.multiplier):
                    return 0
                m = d.multiplier * self._known_response(o.physics, d.multiplier)[0]
                if not self.hopeless(o.physics, m):
                    counts.append(len(self._stored(o.physics, m)))
        return min(counts, default=0)

    def _load(self, physics, demand, got: Sequence[Outcome]) -> float:
        if self.hopeless(physics, demand) or not got:
            return self.least_load(physics, demand) if self.hopeless(physics, demand) else self.expected_load(physics, demand)
        gpus = self.scenario.gpus + (physics[1] if physics[0] == "buy" else 0)
        return sum(o.local_gpu_hours for o in got) / len(got) / (gpus * MONTH_HOURS)

    def _cash(self, option: Option, o: Outcome) -> float:
        s = self.scenario
        return option.monthly_cash(gpu_month=s.gpu_month, cloud=s.cloud, cloud_gpu_hours=o.cloud_gpu_hours,
                                   cloud_jobs=o.cloud_jobs, rate=s.rate, years=s.years)

    def price(self) -> dict:
        """Plain data for the report, the CLI and the web app. Call after some steps have run."""
        s = self.scenario
        ids = [o.label for o in s.options]
        scenarios, ready = [], self.ready()
        for d in s.demand:
            keep = self._stored(("keep",), d.multiplier)[:ready]
            now = self._load(("keep",), d.multiplier, keep)
            overloaded = not carries(now)      # waits stop being steady near 100%, whatever cutoff the person sets
            rows = []
            for option in s.options:
                response, capped = self._known_response(option.physics, d.multiplier)
                got = self._stored(option.physics, d.multiplier * response)[:ready]
                rows.append(self._row(option, d, keep, got, overloaded, response, capped))
            cells = []
            for k, v in enumerate(s.v_grid):
                value = {r["id"]: (r["by_v"][k]["value"], r["load"]) for r in rows if r["by_v"] and not r["guess"]}
                best = best_by_net_benefit(value, s.margin)
                rest = {i: x for i, x in value.items() if i != best}
                second = best_by_net_benefit(rest, s.margin) if best else None
                lead = best
                if best and not overloaded:
                    gains = {r["id"]: (r["by_v"][k]["net"], r["cash"]) for r in rows if r["id"] in value and r["carries"]}
                    lead = leading(gains, [r["id"] for r in rows if r["kind"] in IN_HOUSE], s.enough)
                cells.append({"v": v, "best": best, "lead": lead, "runner_up": second,
                              "margin": value[best][0] - value[second][0] if second else None})
            scenarios.append({"name": d.name, "multiplier": d.multiplier, "overloaded": overloaded, "level": level(now),
                              "options": rows, "cells": cells})
        each = range(len(s.v_grid))
        mark = lambda o: _measured(o) | committed(o, s.cloud.price) | ({"guess": guess_words(o)} if o.guessed else {})
        return {"options": [{"id": i, "kind": o.kind, **mark(o)} for i, o in zip(ids, s.options)],
                "cutoff": s.margin, "enough": s.enough, "v_grid": list(s.v_grid), "v": s.v,
                "replicates": ready, "settled": ready > 0 or not self._cells(None),
                "replicates_planned": s.replicates, "gpu_month": s.gpu_month,
                "scenarios": scenarios, "safest": self._safest(scenarios, ids),
                "answer": [answer_line(scenarios, k, s.margin) for k in each],
                "action": [action(s.options, scenarios, k, s.v_grid, s.margin) for k in each],
                "ways": [ways(scenarios, k) for k in each],
                "speedup": [speedup_note(s.options, scenarios, k, s.margin) for k in each],
                "faster": [if_faster(s.options, scenarios, k) for k in each],
                "changes": [what_would_change(s, scenarios, k) for k in each],
                "prices": [price_check(s, scenarios, k) for k in each],
                "break_even": [break_even(s, scenarios, k) for k in each],
                "turns": [demand_turns(scenarios, k, s.margin) for k in each],
                "policy_information": self._information()}

    def _information(self) -> str:
        return "hindsight" if self.scenario.policy.endswith("_oracle") else "submission"

    def _row(self, option, d, keep, got, overloaded, response, capped) -> dict:
        s = self.scenario
        load = self._load(option.physics, d.multiplier * response, got)
        row = {"id": option.label, "kind": option.kind, "load": load, "carries": carries(load, s.margin),
               "level": level(load, s.margin), "guess": option.guessed, "response": response, "response_capped": capped, "by_v": []}
        n = len(got)
        if not n:
            return {**row, "jobs": None, "wait_h": None, "turnaround_h": None, "cash": None, "cloud_gpu_hours": None,
                    "cloud_jobs": None, "user_queue_hours": None}
        total_jobs = sum(o.jobs for o in got) or 1
        cash = [self._cash(option, o) for o in got]
        mean = lambda xs: sum(xs) / n
        row |= {"jobs": mean([o.jobs for o in got]), "wait_h": sum(o.wait for o in got) / total_jobs,
                "turnaround_h": sum(o.turnaround for o in got) / total_jobs, "cash": mean(cash),
                "cloud_gpu_hours": mean([o.cloud_gpu_hours for o in got]), "cloud_jobs": mean([o.cloud_jobs for o in got]),
                "user_queue_hours": mean([o.user_wait for o in got])}
        for v in s.v_grid:
            if overloaded:   # no steady baseline: rank by total cost, and show no net benefit
                total = mean([c + v * o.turnaround for c, o in zip(cash, got)])
                row["by_v"].append({"value": -total, "total_cost": total, "net": None, "share_positive": None, "p10": None,
                                    "worst_tenth": None, "nets": None})
                continue
            nets = [net_benefit(v, k.tau, o.tau, k.jobs, o.jobs, c) for k, o, c in zip(keep, got, cash)]
            row["by_v"].append({"value": mean(nets), "total_cost": mean([c + v * o.turnaround for c, o in zip(cash, got)]),
                                "net": mean(nets), "share_positive": mean([x > 0 for x in nets]), "p10": percentile(nets, .1),
                                "worst_tenth": sum(sorted(nets)[:ceil(n / 10)]) / ceil(n / 10), "nets": nets})
        return row

    def _safest(self, scenarios: list[dict], ids: list[str]) -> list[dict]:
        """Per v: the option with the smallest largest-regret among those that carry every scenario."""
        rows = {i: [r for s in scenarios for r in s["options"] if r["id"] == i] for i in ids}
        able = [i for i in ids if all(r["carries"] and r["by_v"] and not r["guess"] for r in rows[i])]
        out = []
        for k, v in enumerate(self.scenario.v_grid):
            # Regret is measured against the best option in each scenario, even one that fails elsewhere.
            table = {i: [r["by_v"][k]["value"] for r in rows[i]] for i in able}
            regret = {}
            if table:
                top = [max(r["by_v"][k]["value"] for r in s["options"] if r["carries"] and r["by_v"] and not r["guess"])
                       for s in scenarios]
                regret = max_regret({**table, "": top})
                del regret[""]
            best = min(regret, key=regret.get) if regret else None
            out.append({"v": v, "id": best, "max_regret": regret.get(best), "regrets": regret})
        return out

    def marginal(self, demand: float) -> list[dict]:
        """Value per month of each added GPU over the one before, for every v. No induced demand."""
        s, out, before = self.scenario, [], None
        pools = {p: self._stored(p, demand) for p in self._marginal_physics()}
        ready = min((len(got) for p, got in pools.items() if not self.hopeless(p, demand)), default=0)
        for physics, got in pools.items():
            got = got[:ready]
            load = self._load(physics, demand, got)
            usable = carries(load, s.margin) and bool(got)
            if physics[0] == "buy":
                nets = None
                if usable and before:
                    saved = sum(b.turnaround - g.turnaround for b, g in zip(before, got)) / ready
                    nets = [v * saved - s.gpu_month for v in s.v_grid]
                out.append({"gpu": physics[1], "load": load, "carries": carries(load, s.margin), "net_by_v": nets})
            before = got if usable else None
        return out


# Words

IN_HOUSE = ("reschedule", "optimize")      # staff time, no new hardware


def share_of_best(d: dict, k: int) -> float:
    """The leading option's gain as a share of the best one's."""
    net = {r["id"]: r["by_v"][k]["net"] for r in d["options"] if r["by_v"]}
    return net[d["cells"][k]["lead"]] / net[d["cells"][k]["best"]]


def phrase(kind: str, label: str) -> str:
    """An option as the subject of a sentence."""
    rest = label.split(" ", 1)[1]
    return {"keep": "keeping the current pool", "buy": f"buying {rest}", "commit": f"committing {rest}",
            "rent": f"renting {rest.replace(' h', ' hours')} of waiting",
            "reschedule": "switching to backfill", "optimize": f"speeding up {rest}"}[kind]


def demand_words(name: str, multiplier: float) -> str:
    return "today's demand" if multiplier == 1 else name if name[:1] in "+-" else f"{name} demand"


def sentence(opening: str, rest: str) -> str:
    return opening + rest if opening else rest[0].upper() + rest[1:]


def answer_line(scenarios: list[dict], k: int, margin: float = MARGIN) -> str:
    """The headline for one value of an hour: today's leading option, then each change as demand grows."""
    kinds = {r["id"]: r["kind"] for s in scenarios for r in s["options"]}
    start = next((i for i, s in enumerate(scenarios) if s["multiplier"] == 1), 0)
    out, last, said = [], object(), "normal"
    for i, s in enumerate(scenarios[start:]):
        best, where = s["cells"][k]["lead"], demand_words(s["name"], s["multiplier"])
        opening = f"At {where}, "
        now = "strict" if s["level"] == "normal" and not s["options"][0]["carries"] else s["level"]
        if now != said:
            said = now
            subject = where if where.endswith("demand") else f"demand at {where}"
            if said != "normal":
                out.append(sentence("", f"{subject} exceeds capacity, so the queue keeps growing.") if said == "over" else
                           f"{opening}the current pool has very long waits and little headroom." if said == "tight" else
                           f"{opening}the current pool is past your {percent(margin)} cutoff.")
                opening = ""
        if best == last:
            continue
        last = best
        if best is None:
            out.append(sentence(opening, f"no listed option stays below {percent(margin)} busy."))
            continue
        words = phrase(kinds[best], best)
        if i == 0 and kinds[best] == "keep":
            out.append(sentence(opening, "nothing beats keeping the current pool."))
        elif s["overloaded"]:
            out.append(sentence(opening, f"{words} costs least."))
        elif i == 0 and best != s["cells"][k]["best"]:
            out.append(sentence(opening, f"{words} gets {share_of_best(s, k):.0%} of the best gain with no new hardware."))
        elif i == 0:
            out.append(sentence(opening, f"{words} pays best."))
        else:
            out.append(sentence(opening, f"{words} takes over."))
    return " ".join(out)


def _measured(option: Option) -> dict:
    """The speedup worked out from measured runs, with the least and most any one of them gained."""
    if not option.measured:
        return {}
    each = [floor(before / after * 100 + 1e-9) / 100 for before, after in option.measured]
    return {"measured": {"speedup": option.speedup, "runs": len(each), "low": min(each), "high": max(each)}}


def committed(option: Option, hourly: float) -> dict:
    """When a committed rental beats paying by the hour, in words, and what is owed in all."""
    if option.kind != "commit":
        return {}
    above = commit_above(option.price, hourly)
    owed = f"{option.add_gpus * option.price * MONTH_HOURS * option.months:,.0f}"
    if above is None or above >= 1:
        words = "Committing is not worth it at this price. Paying by the hour costs no more, even with the GPUs in use all the time."
    else:
        words = f"Committing is worth it if you use these GPUs more than {above:.1%} of the time."
    return {"commit": {"above": above, "words": f"{words} That is ${option.price:,.2f} against ${hourly:,.2f} an hour. You owe "
                       f"${owed} over {option.months} month{'s' if option.months > 1 else ''}, used or not."}}


def guess_words(option: Option) -> str:
    """How a speedup nobody has measured is marked wherever it is listed."""
    return f"if you can make {'jobs' if option.share == 1 else f'{option.share:.0%} of jobs'} {option.speedup:g}x faster"


def if_faster(options: Sequence[Option], scenarios: list[dict], k: int) -> str | None:
    """What the best guessed speedup would be worth today. It comes after the answer, never in its place."""
    today = next((s for s in scenarios if s["multiplier"] == 1), None)
    able = {r["id"]: r for r in today["options"] if r["guess"] and r["carries"] and r["by_v"]} if today else {}
    if not able:
        return None
    top = max(able.values(), key=lambda r: r["by_v"][k]["value"])
    option = next(o for o in options if o.label == top["id"])
    worth = (f"hold the average wait at {top['wait_h']:.2f} hours" if today["overloaded"] else
             f"leave you ${top['by_v'][k]['net']:,.0f} a month better off" if top["by_v"][k]["net"] > 0 else "not pay for itself")
    words = guess_words(option)
    return (f"{words[0].upper()}{words[1:]}, that would {worth}, for about ${top['cash']:,.0f} a month of work. "
            "Nobody has measured this speedup, so it is not the answer. Time a job before and after a change, enter both, "
            "and it can be.")


def speedup_note(options: Sequence[Option], scenarios: list[dict], k: int, margin: float = MARGIN) -> dict | None:
    """When measured faster code is today's answer: what that takes for granted, and the best option without it."""
    today = next((s for s in scenarios if s["multiplier"] == 1), None)
    best = today and next((o for o in options if o.label == today["cells"][k]["lead"]), None)
    if not best or best.kind != "optimize":
        return None
    jobs = "every job" if best.share == 1 else f"{best.share:.0%} of jobs"
    rows = {r["id"]: r for r in today["options"] if r["kind"] != "optimize" and r["by_v"]}
    other = best_by_net_benefit({i: (r["by_v"][k]["value"], r["load"]) for i, r in rows.items()}, margin)
    if other is None:
        words = f"no listed option stays below {percent(margin)} busy"
    elif rows[other]["kind"] == "keep":
        words = "nothing listed beats keeping the current pool"
    elif today["overloaded"]:
        words = f"{phrase(rows[other]['kind'], other)} costs least, adding ${rows[other]['cash']:,.0f} a month"
    else:
        words = f"{phrase(rows[other]['kind'], other)} is best, ${rows[other]['by_v'][k]['net']:,.0f} a month better off"
    work = f"{best.hours:g} hours of work" + (f" and ${best.other:,.0f}" if best.other else "")
    m = _measured(best)["measured"]
    one = m["runs"] == 1
    spread = "" if one else f" in total, {m['low']:.2f}x to {m['high']:.2f}x each"
    return {"if": (f"Only if {jobs} gain{'s' if best.share == 1 else ''} what the {'one' if one else m['runs']} you measured did: "
                   f"{best.speedup:g}x{spread}. It takes {work}."),
            "without": f"Without a speedup, {words}."}


def action(options: Sequence[Option], scenarios: list[dict], k: int, grid: Sequence[float], margin: float = MARGIN) -> dict | None:
    """What to do at today's demand, and what that takes for granted."""
    today = next((s for s in scenarios if s["multiplier"] == 1), None)
    if not today:
        return None
    best = next((o for o in options if o.label == today["cells"][k]["lead"]), None)
    if not best:
        return {"do": f"No listed option works. None stays below {percent(margin)} busy.", "if": "Assumes today's demand."}
    out = {"do": _do(best, today), "if": ""}
    if (top := next(o for o in options if o.label == today["cells"][k]["best"])) is not best:
        gain = next(r["by_v"][k]["net"] for r in today["options"] if r["id"] == top.label)
        out["second"] = (f"Highest gain: {_do(top, today)} That is ${gain:,.0f} a month better off. "
                         f"The answer above gets {share_of_best(today, k):.0%} of that with no new hardware.")
    if best.kind == "optimize":
        return out | {"if": speedup_note(options, scenarios, k, margin)["if"]}
    if len({c["lead"] for c in today["cells"]}) == 1 and len(grid) > 1:
        return out | {"if": "Assumes today's demand. The answer is the same at every value of an hour tried, "
                            f"${min(grid):,g} to ${max(grid):,g}."}
    return out | {"if": f"Assumes today's demand, and that a result one hour sooner is worth ${grid[k]:,g}. "
                        "That value is a guess you can change."}


def _do(option: Option, today: dict) -> str:
    """One option as an instruction, with what it costs."""
    cash = f"${next(r['cash'] for r in today['options'] if r['id'] == option.label):,.0f} a month"
    wait = f"{option.max_wait_h:g} hour{'' if option.max_wait_h == 1 else 's'}"
    more = f"{option.add_gpus} more GPU{'s' if option.add_gpus > 1 else ''}"
    return {"keep": "Change nothing. No listed option is worth its cost.",
            "buy": f"Buy {more}. That costs about {cash}.",
            "rent": f"Rent cloud GPUs for jobs that have waited {wait}. That costs about {cash}.",
            "commit": f"Commit to renting {option.add_gpus} GPU{'s' if option.add_gpus > 1 else ''} for {option.months} "
                      f"month{'s' if option.months > 1 else ''}. That costs about {cash}, used or not.",
            "reschedule": f"Switch to backfill. It needs no new hardware, and about {cash} of staff time.",
            "optimize": f"Speed up the code{'' if option.share == 1 else f' for {option.share:.0%} of jobs'}. "
                        f"The work costs about {cash}."}[option.kind]


PRICE_STEPS = (.5, .75, 1, 1.25, 2)    # used when the scenario gives no low and high price


def _priced(scenario: Scenario, d: dict, k: int, what: str, price: float) -> dict[str, tuple[float, float]]:
    """Value and load of every option at one demand if one price were different. Money only, from the stored averages."""
    s, own, value = scenario, scenario.raw["ownership"], {}
    month, cloud = s.gpu_month, s.cloud
    if what == "gpu":
        month = ownership_cost(price, price * own["resale_share"], own["yearly_cost"], s.rate, s.years)
    else:
        cloud = replace(s.cloud, price=price)
    for option, r in zip(s.options, d["options"]):
        if r["by_v"] and not option.guessed:
            cash = option.monthly_cash(gpu_month=month, cloud=cloud, cloud_gpu_hours=r["cloud_gpu_hours"], cloud_jobs=r["cloud_jobs"],
                                       rate=s.rate, years=s.years)
            value[r["id"]] = r["by_v"][k]["value"] + r["cash"] - cash, r["load"]
    return value


def _now(scenario: Scenario, what: str) -> float:
    return scenario.raw["ownership"]["price"] if what == "gpu" else scenario.cloud.price


WAYS = (("reschedule", "Fix the queue"), ("rent", "Rent cloud GPUs"), ("commit", "Commit to a rental"), ("buy", "Buy GPUs"))


def ways(scenarios: list[dict], k: int) -> list[dict]:
    """The best listed option of each kind at today's demand. Gain is None when today's pool has no steady wait."""
    today, out = next((d for d in scenarios if d["multiplier"] == 1), None), []
    for kind, name in WAYS if today else ():
        listed = [r for r in today["options"] if r["kind"] == kind]
        if kind == "commit" and not listed:
            continue        # optional, so it is not missed
        able = [r for r in listed if r["carries"] and r["by_v"]]
        best = max(able, key=lambda r: r["by_v"][k]["value"], default=None)
        why = (None if best else "Every listed option leaves the GPUs too busy." if listed
               else "Your queue already uses backfill." if kind == "reschedule" else "Not in the list of options.")
        out.append({"name": name, "option": best and best["id"], "gain": best and best["by_v"][k]["net"],
                    "cost": best and best["cash"], "wait_h": best and best["wait_h"], "why": why})
    return out


def price_check(scenario: Scenario, scenarios: list[dict], k: int) -> list[dict]:
    """The best option for each demand at other prices: the scenario's low and high, else half to double."""
    out = []
    for what in ("gpu", "cloud"):
        now, given = _now(scenario, what), scenario.price_range.get(what)
        steps = [("Low", given[0]), ("Base", now), ("High", given[1])] if given else [(None, now * f) for f in PRICE_STEPS]
        for case, price in steps:
            same = price == now
            if same and case in ("Low", "High"):
                continue
            best = [d["cells"][k]["best"] if same else best_by_net_benefit(_priced(scenario, d, k, what, price), scenario.margin)
                    for d in scenarios]
            words = f"${price:,.0f}" if what == "gpu" else f"${price:,.2f} an hour"
            out.append({"what": "GPU" if what == "gpu" else "Cloud", "case": case, "price": words, "now": same, "best": best})
    return out


def break_even(scenario: Scenario, scenarios: list[dict], k: int) -> list[dict]:
    """For each demand, the GPU price and cloud price at which the best option changes, with the one that takes over.

    Every option's value is a straight line in either price, so the points are exact for the stored averages.
    """
    out = []
    for d in scenarios:
        best, row = d["cells"][k]["best"], {"gpu": {"below": None, "above": None}, "cloud": {"below": None, "above": None}}
        for what in row if best else ():
            now = _now(scenario, what)
            far = now or 1.0
            free, there = (_priced(scenario, d, k, what, p) for p in (0.0, far))
            for other, (value, load) in there.items():
                if other == best or not carries(load, scenario.margin):
                    continue
                lead = free[best][0] - free[other][0]
                slope = (there[best][0] - value - lead) / far
                if abs(slope) < 1e-12:
                    continue
                at, side = -lead / slope, "above" if slope < 0 else "below"
                if at < 0 or (side == "above" and at < now) or (side == "below" and at > now):
                    continue                # below zero, or a tie at today's price
                old = row[what][side]
                if old is None or (at < old["at"] if side == "above" else at > old["at"]):
                    row[what][side] = {"at": at, "id": other}
        out.append({"demand": d["name"], "best": best, **row})
    return out


def demand_turns(scenarios: list[dict], k: int, margin: float = MARGIN) -> list[str]:
    """Between which demand levels the best option changes. The exact level in between is not worked out."""
    out = []
    for a, b in zip(scenarios, scenarios[1:]):
        was, now = a["cells"][k]["best"], b["cells"][k]["best"]
        if was != now:
            here, there = demand_words(a["name"], a["multiplier"]), demand_words(b["name"], b["multiplier"])
            then = f"{was} gives way to {now}" if was and now else f"{now} becomes best" if now else (
                f"{was} stops working, and no listed option stays below {percent(margin)} busy")
            out.append(f"Between {here} and {there}, {then}.")
    return out


def what_would_change(scenario: Scenario, scenarios: list[dict], k: int) -> list[str]:
    """Where today's best option stops being best, from the stored averages. Straight-line arithmetic."""
    out = []
    for s in scenarios:
        best, v = s["cells"][k]["best"], scenario.v_grid[k]
        if best is None:
            continue
        rows = {r["id"]: r for r in s["options"] if r["carries"] and r["by_v"] and not r["guess"]}
        hours = lambda r: (r["by_v"][k]["value"] + r["cash"]) / v if v else 0
        low, high, below, above = 0.0, None, None, None
        for other, r in rows.items():
            slope = hours(rows[best]) - hours(r)
            if other == best or abs(slope) < 1e-9:
                continue
            crossing = (rows[best]["cash"] - r["cash"]) / slope
            if slope > 0 and crossing > low:
                low, below = crossing, other
            if slope < 0 and (high is None or crossing < high):
                high, above = crossing, other
        where = demand_words(s["name"], s["multiplier"])
        parts = []
        if below:
            parts.append(f"below ${low:,.2f} per job-hour, {below}")
        if above:
            parts.append(f"above ${high:,.2f} per job-hour, {above}")
        if parts:
            out.append(f"At {where}, {best} is best. That changes " + "; ".join(parts) + ".")
        else:
            out.append(f"At {where}, {best} is best at every value of an hour.")
    return out
