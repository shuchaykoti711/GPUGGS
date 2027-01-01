"""What a finished diagnosis predicts, small enough to keep and compare with a later log. Rules in docs/spec.md section 13.

No names and no jobs. The log is only a fingerprint of its times and sizes. The date comes from the caller, because nothing
here reads a clock.
"""
from __future__ import annotations

import json
from datetime import datetime

from .importer import ImportProblem
from .metrics import rounded


def _plain(x):
    """24.0 as 24, because a browser writes it that way. The same forecast is then the same text everywhere."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return int(x) if isinstance(x, float) and x.is_integer() else x


def _waits(fixes: dict) -> list[dict]:
    """One line for every replay: the fix, the guesses behind it, the average wait, and the change from submit to finish."""
    jobs, now, out = fixes["hurt"]["jobs"], fixes["now_h"], []
    for r in fixes["rows"] + fixes["could"]:
        for end in r["ends"] if r.get("guess") else [r]:
            at = {r["id"]: end["at"]} if end is not r else {}
            for x in end.get("slowed") or [end]:
                slower = {"slower": x["slower"]} if "slower" in x else {}
                out.append({"id": r["id"], "name": r["name"], **({"guess": at | slower} if at or slower else {}),
                            "average_wait_h": now * (1 - x["cut"]) / jobs, "sooner_h": x["total_h"]})
    return out


def forecast(view: dict, date: str) -> str:
    """The file, as JSON. view is a finished diagnosis, with costs at the prices in use. date is like 2026-12-31."""
    try:
        if datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d") != date:
            raise ValueError
    except (TypeError, ValueError):
        raise ImportProblem(f"{date!r} is not a date like 2026-12-31.") from None
    fixes = view.get("fixes")
    if not fixes or not fixes["rows"] or not fixes.get("tried"):
        raise ImportProblem("There is no forecast to save, because no fix was compared for this log.")
    costs, s, waits = fixes["costs"], view["settings"], _waits(fixes)
    tried = lambda key: sorted({x["guess"][key] for x in waits if key in x.get("guess", {})})
    everyone = view["match"]["rows"][-1]
    return json.dumps(_plain(rounded({
        "what": "G-PUGGs forecast",
        "date": date,
        "version": view["version"],
        "log": view["log"],
        "settings": {k: s[k] for k in ("gpus", "policy", "partition", "gpu_type", "no_slices", "before", "patience", "gpu_gb", "fill")}
        | {"seed": view["seed"]} | {k: costs[k] for k in ("enough", "wage", "hours", "ownership")},
        "guesses": {"slower": tried("slower"), "share": tried("share") or [s["share"]] * bool(tried("slower")), "idle": tried("idle"),
                    "run_times": next((r["times"] for r in fixes["rows"] if r.get("times")), None)},
        "answer": {"words": costs["answer"], "fix": costs["named"]},
        "holds_up": costs["holds"],
        "waits": {"jobs": everyone["jobs"], "recorded_h": everyone["real_h"], "today_h": everyone["replayed_h"], "with": waits},
    })), indent=1) + "\n"
