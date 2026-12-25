"""The engine as the web app sees it: JSON text in, JSON text out, one small step at a time.

The browser worker decides when to pause or stop. Nothing here reads a clock, a file or the network.
"""
from __future__ import annotations

import json

from .scenario import DEFAULT, ScenarioError, parse
from .study import FIRST_BATCH, Outcome, Study


class Session:
    def __init__(self) -> None:
        self.study: Study | None = None
        self.log = None
        self._shipped: tuple = (None, {})
        self._steps = iter(())

    def set_scenario(self, text: str) -> str:
        """Replace the scenario. Simulations are kept when only money changed."""
        try:
            scenario = parse(json.loads(text))
            if scenario.imported and self.log is None:
                raise ScenarioError("import a job log first")
        except ValueError as error:
            return json.dumps({"error": str(error)})
        self.study = self.study.update(scenario, self.log) if self.study else Study(scenario, self.log)
        if scenario.physics == self._shipped[0]:     # back to the example: no need to simulate it
            self.study.outcomes.update(self._shipped[1])
        self._steps = iter(())
        return json.dumps({"error": None, "replicates": scenario.replicates})

    def restore(self, text: str) -> None:
        """Load precomputed simulations for the current scenario."""
        self._shipped = (self.study.scenario.physics, undump(json.loads(text)))
        self.study.outcomes.update(self._shipped[1])

    def begin(self, replicates: int, marginal: float | None = None) -> None:
        self._steps = self.study.steps(replicates, marginal)

    def step(self) -> list[int] | None:
        """One simulation. Returns [done, total], or None when nothing is left."""
        return list(next(self._steps, None) or ()) or None

    def view(self) -> str:
        return json.dumps(view(self.study), allow_nan=False)


def view(study: Study) -> dict:
    """Everything the app draws, with a marginal table for each demand that has one."""
    out = study.price()
    out["marginal"] = {}
    for d in study.scenario.demand:
        rows = study.marginal(d.multiplier)
        if any(r["net_by_v"] for r in rows) or all(not r["carries"] for r in rows):
            out["marginal"][d.name] = rows
    out["first_batch"] = FIRST_BATCH
    out["simulations"] = study.simulations
    return _rounded(out)


def default_scenario() -> str:
    return json.dumps(DEFAULT)


def dump(study: Study) -> list:
    return [[list(p), m, r, [round(x, 6) for x in o]] for (p, m, r), o in study.outcomes.items()]


def undump(rows: list) -> dict:
    return {(tuple(p), m, r): Outcome(*o) for p, m, r, o in rows}


def _rounded(x):
    if isinstance(x, float):
        return round(x, 4)
    if isinstance(x, dict):
        return {k: _rounded(v) for k, v in x.items()}
    return [_rounded(v) for v in x] if isinstance(x, (list, tuple)) else x
