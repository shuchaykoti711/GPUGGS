"""The engine as the web app sees it: JSON text in, JSON text out, one small step at a time.

The browser worker decides when to pause or stop. Nothing here reads a clock, a file or the network.
"""
from __future__ import annotations

import json
from hashlib import sha256
from typing import NamedTuple

from . import modelpick
from .demand import MIN_WEEKS
from .diagnose import Diagnosis, costs, start
from .diagnose import report as waiting_report
from .economics import MARGIN, percent
from .export import export
from .fixcost import cost
from .forecast import forecast
from .importer import ALL, SLICE, Columns, ImportProblem, RawLog, header, prepare, read_log
from .ipw import read_summaries
from .metrics import rounded
from .modelchoice import ChoiceError, analyze
from .modelpick import pick, results
from .reliability import EXAMPLE, grade
from .replay import replay
from .report import render, scope
from .scenario import DEFAULT, Scenario, ScenarioError, parse
from .study import FIRST_BATCH, Log, Outcome, Study


class Checked(NamedTuple):
    """How far results for a workload can be trusted."""
    reliability: dict
    quality: dict | None
    log: Log | None


SYNTHETIC = Checked(EXAMPLE, None, None)


class Session:
    def __init__(self) -> None:
        self.study: Study | None = None
        self.raw_log: RawLog | None = None
        self.checked = SYNTHETIC
        self._ready: dict = {}
        self._shipped: tuple = (None, {})
        self._steps = iter(())
        self._diagnosis: Diagnosis | None = None
        self._replays = iter(())

    def set_scenario(self, text: str) -> str:
        """Replace the scenario. Simulations are kept when only money changed."""
        try:
            scenario = parse(json.loads(text))
            checked = self._check(scenario)
            study = self.study.update(scenario, checked.log) if self.study else Study(scenario, checked.log)
        except ValueError as error:
            return json.dumps({"error": str(error)})
        self.checked, self.study = checked, study
        if scenario.physics == self._shipped[0]:     # back to the example: no need to simulate it
            self.study.outcomes.update(self._shipped[1])
        self._steps = iter(())
        return json.dumps({"error": None, "replicates": scenario.replicates})

    def read_log(self, text: str) -> str:
        """Parse a job log and keep it. Returns what the person needs to choose a partition, GPU type and pool size."""
        log, info = _look(text)
        if log:
            self.raw_log, self._ready = log, {}
        return json.dumps(info)

    def look(self, text: str) -> str:
        """The same for a file that is not kept yet, so the open pool stays as it is. text holds log, and columns matched by hand."""
        ask = json.loads(text)
        columns = ask.get("columns") or {}
        info = _look(ask["log"], columns)[1]
        if columns and not info["error"]:
            info["header"] = header(ask["log"], columns)
        return json.dumps(info)

    def forget_log(self) -> None:
        """Another pool is opened. Its jobs must never come from the log of the one before."""
        self.raw_log, self._ready = None, {}

    def _check(self, scenario: Scenario) -> Checked:
        if not scenario.imported:
            return SYNTHETIC
        if self.raw_log is None:
            raise ScenarioError("import a job log first")
        key = (scenario.partition, scenario.gpu_type, scenario.no_slices, scenario.gpus)
        if key not in self._ready:
            self._ready[key] = prepare(self.raw_log, scenario.gpus, *key[:3])
        ready = self._ready[key]
        graded = (*key, scenario.policy)
        if graded not in self._ready:
            self._ready[graded] = grade(ready, scenario.gpus, scenario.policy)
        return Checked(self._ready[graded], ready.quality, ready.log)

    def restore(self, text: str) -> None:
        """Load precomputed simulations for the current scenario."""
        self._shipped = (self.study.scenario.physics, undump(json.loads(text)))
        self.study.outcomes.update(self._shipped[1])

    def begin(self, replicates: int, marginal: float | None = None) -> None:
        self._steps = self.study.steps(replicates, marginal)

    # Several sessions with the same scenario can share the work, task by task.

    def tasks(self, replicates: int, marginal: float | None = None) -> str:
        return json.dumps(self.study.tasks(replicates, marginal))

    def begin_task(self, kind: str, n: int, marginal: float | None = None) -> None:
        self._steps = self.study.run_task(kind, n, marginal)

    def share(self, kind: str, n: int) -> str:
        """What a finished task produced, exact to the last digit."""
        return self._pack(*self.study.results_of(kind, n))

    def responses(self) -> str:
        """All solved induced demand. Another session needs it before it can run replicates."""
        return self._pack({}, self.study.responses)

    def finished(self) -> str:
        """Every simulation so far. After set_scenario with the same inputs and log, merge brings them back."""
        return self._pack(self.study.outcomes, self.study.responses)

    @staticmethod
    def _pack(outcomes: dict, responses: dict) -> str:
        return json.dumps([[[*k, o] for k, o in outcomes.items()], list(responses.items())])

    def merge(self, text: str) -> None:
        outcomes, responses = json.loads(text)
        self.study.outcomes.update(undump(outcomes))
        self.study.responses.update({(tuple(k[0]), *k[1:]): tuple(x) for k, x in responses})

    def step(self) -> list[int] | None:
        """One simulation. Returns [done, total], or None when nothing is left."""
        return list(next(self._steps, None) or ()) or None

    def view(self) -> str:
        return json.dumps(view(self.study, self.checked), allow_nan=False)

    # Why jobs waited in the log, and which fix would help most. It runs beside the simulation above.

    def diagnose(self, ask: str) -> str:
        """The waiting at once. The fixes follow with diagnose_step."""
        self._diagnosis, shown = start(self.raw_log, ask)
        self._replays = self._diagnosis.steps() if self._diagnosis else iter(())
        return shown

    def diagnose_step(self) -> list[int] | None:
        return list(next(self._replays, None) or ()) or None

    def diagnosed(self) -> str:
        return json.dumps(self._diagnosis.view(), allow_nan=False)

    def why_report(self, text: str) -> str:
        """A finished diagnosis as html, md, json or csv. text holds view, name and form."""
        ask = json.loads(text)
        return waiting_report(ask["view"], ask["name"], ask["form"])

    def why_forecast(self, text: str) -> str:
        """The forecast of a finished diagnosis as a small file. text holds view and date."""
        ask = json.loads(text)
        try:
            return json.dumps({"error": None, "text": forecast(ask["view"], ask["date"])})
        except ImportProblem as problem:
            return json.dumps({"error": str(problem)})

    def why_costs(self, text: str) -> str:
        """What the ranked fixes cost at someone's own prices. text holds rows and prices."""
        return costs(text)

    def replay(self, ids: str) -> str:
        """One week of jobs under each named option."""
        return json.dumps(replay(self.study, json.loads(ids)))

    def choose(self, text: str) -> str:
        return choose(text)

    def summaries(self, text: str) -> str:
        return json.dumps(read_summaries(json.loads(text)))

    def pick(self, text: str) -> str:
        return pick(text)

    def results(self, text: str) -> str:
        return results(text)

    def first_fix(self) -> dict | None:
        """The fix that comes first for an imported log, or None. Replays the whole log."""
        raw = self.study.scenario.raw
        w, staff = raw["workload"], raw.get("staff") or {}
        if w["kind"] != "import":
            return None
        ask = {**raw["pool"], **{k: w[k] for k in ("partition", "gpu_type", "no_slices") if k in w}}
        ask.pop("cutoff", None)
        if json.loads(self.diagnose(json.dumps(ask))).get("error"):
            return None
        while not self._diagnosis.ranked and self.diagnose_step():
            pass
        fixes = self._diagnosis.view()["fixes"]
        if not (fixes and fixes["rows"]):
            return None
        prices = {"ownership": raw["ownership"], "enough": raw.get("enough"),
                  "wage": staff.get("wage"), "hours": staff.get("hours", {})}
        return cost(fixes["rows"] + fixes["could"], prices)["lead"]

    def report(self, form: str, first: str = "") -> str:
        """The results so far as html, md, json or csv. first is the fix that comes before them, as JSON."""
        s, shown = self.study.scenario, view(self.study, self.checked)
        lead = json.loads(first) if first else None
        k = min(range(len(s.v_grid)), key=lambda i: abs(s.v_grid[i] - s.v))
        act = shown["action"][k] if shown["advice"] == "full" else None
        if lead and lead["id"] == "backfill" and act and act["do"].startswith("Switch to backfill"):
            lead = None         # both say the same
        if lead:
            shown = {"first": lead, **shown}
        return export("GPU Planning", shown, s.raw, s.seed, form) if form in ("json", "csv") else render(s, shown, form, lead)

    def export(self, text: str) -> str:
        """A model page's result as json or csv. text holds tool, inputs and form."""
        ask = json.loads(text)
        tools = {"pick": ("Which model should you run", modelpick.analyze), "choose": ("Balancing models", analyze)}
        name, work = tools[ask["tool"]]
        return export(name, work(ask["inputs"]), ask["inputs"], None, ask["form"])


def _look(text: str, columns: dict | None = None) -> tuple[RawLog | None, dict]:
    """A parsed log and what it holds, or none and what is wrong with it."""
    try:
        log = read_log(text, columns=columns)
        if not log.rows:
            prepare(log, 1)      # raises with the reason
    except Columns as problem:
        return None, {"error": str(problem), "found": problem.found, "missing": problem.missing}
    except ImportProblem as problem:
        return None, {"error": str(problem)}
    parts = []
    for p in log.partitions:
        kinds = log.kinds(p["name"]).most_common()
        whole = log.only(p["name"], ALL, True)
        types = [{"name": k, "jobs": n, "peak_gpus": log.only(p["name"], k, True).peak()} for k, n in kinds if not SLICE.search(k)]
        parts.append({**p, "peak_gpus": whole.peak(), "types": types,
                      "slices": [{"name": k, "jobs": n} for k, n in kinds if SLICE.search(k)]})
    return log, {"error": None, "format": log.format, "rows_read": log.read, "partitions": parts, "renamed": log.renamed,
                 "hash": text_hash(text)}


def text_hash(text: str) -> str:
    """Tells one job log from another."""
    return sha256(text.encode()).hexdigest()[:12]


def choose(text: str) -> str:
    """Which model to use, for the page that compares models."""
    try:
        return json.dumps({"error": None, "result": analyze(json.loads(text))})
    except ChoiceError as error:
        return json.dumps({"error": str(error)})


def advice(reliability: dict, weeks: int | None) -> str:
    """full: show the headline. results: dollars without a headline. none: no dollars unless the person explores."""
    if weeks is not None and weeks < MIN_WEEKS:
        return "none"
    return {"supported": "full", "example": "full", "caution": "results"}.get(reliability["grade"], "none")


def cloud_words(scenario: Scenario) -> str:
    """What the results take for granted about the cloud."""
    cloud = scenario.cloud
    speed = "at the same speed there" if cloud.speed == 1 else f"{cloud.speed:g}x as fast there"
    if cloud.max_gpus is None:
        return f"Cloud capacity is unlimited and jobs run {speed}."
    return (f"At most {cloud.max_gpus:,} cloud GPUs run at once. A job that finds none free stays in line for "
            f"your GPUs or the cloud, whichever is free first. Jobs run {speed}.")


def limits(scenario: Scenario) -> list[str]:
    """What every result assumes."""
    out = ["One pool of identical GPUs. No priorities, fairshare, node placement or preemption. "
           "GPU sharing is modeled only in Which fix, in a simple, optimistic way.",
           cloud_words(scenario),
           f"Options that leave the GPUs {percent(scenario.margin)} busy or more are not recommended. "
           "That cutoff is a chosen safety margin"
           + (f", and you moved it from {percent(MARGIN)}." if scenario.margin != MARGIN else "."),
           "G-PUGGs compares options under demand you choose. It does not predict demand or the return on a purchase."]
    if scenario.imported:
        out.append("Added demand repeats recorded jobs within 12 hours of the original. That makes busy periods busier than "
                   "independent growth would, so waits above today's demand lean high.")
    if scenario.policy.endswith("_oracle"):
        out.append("The chosen scheduler sees true runtimes. That is hindsight: no real scheduler can do it.")
    if scenario.elasticity:
        out.append("Induced demand is experimental. How GPU users respond to shorter waits is not established.")
    return out


def view(study: Study, checked: Checked) -> dict:
    """Everything the app draws, with a marginal table for each demand that has one."""
    out = study.price()
    out["marginal"] = {}
    for d in study.scenario.demand:
        rows = study.marginal(d.multiplier)
        if any(r["net_by_v"] for r in rows) or all(not r["carries"] for r in rows):
            out["marginal"][d.name] = rows
    out["first_batch"] = FIRST_BATCH
    out["reliability"], out["quality"] = checked.reliability, checked.quality
    out["advice"] = advice(checked.reliability, checked.log and checked.log.weeks)
    out["limits"] = limits(study.scenario)
    out["scope"] = scope(study.scenario) if checked.quality and checked.reliability.get("by_size") else ""
    out["simulations"] = study.simulations
    return rounded(out)


def default_scenario() -> str:
    return json.dumps(DEFAULT)


def dump(study: Study) -> list:
    return [[list(p), m, r, [round(x, 6) for x in o]] for (p, m, r), o in study.outcomes.items()]


def undump(rows: list) -> dict:
    return {(tuple(p), m, r): Outcome(*o) for p, m, r, o in rows}
