"""Grade how well the engine reproduces a pool's own past waits."""
from __future__ import annotations

from statistics import mean, median

from .backtest import replay_window
from .demand import WEEK
from .importer import Ready
from .metrics import error_factor

WINDOW = 4 * WEEK            # 28 days
SUPPORTED_WINDOWS, SUPPORTED_FACTOR = 4, 1.5
CAUTION_WINDOWS, CAUTION_FACTOR = 2, 2.0
DISCLAIMER = "This checks past queues. It does not prove a purchase will help."
LABELS = {"supported": "Supported by past queues", "caution": "Caution", "not_supported": "Not supported",
          "example": "Example workload, exploration only"}
EXAMPLE = {"grade": "example", "label": LABELS["example"], "windows": [], "median_factor": None, "median_zero_factor": None,
           "reason": "The jobs are synthetic, so there is no past to check against. Import a log to grade the engine on your pool.",
           "note": DISCLAIMER}


def decide(windows: int, factor: float | None, zero: float | None) -> tuple[str, str]:
    """Grade and reason, from the number of windows and the median error factors."""
    if not windows:
        return "not_supported", "No 28 day window could be checked."
    n = f"{windows} window{'s' if windows > 1 else ''}"
    if factor >= zero:
        return "not_supported", (f"Over {n}, the engine missed by {factor:.2f}x, "
                                 f"no better than always predicting zero wait ({zero:.2f}x).")
    text = f"Over {n} of 28 days, simulated mean waits were typically within {factor:.2f}x of recorded ones."
    if windows >= SUPPORTED_WINDOWS and factor <= SUPPORTED_FACTOR:
        return "supported", text
    if windows >= CAUTION_WINDOWS and factor <= CAUTION_FACTOR:
        missing = f"{SUPPORTED_WINDOWS} windows" if windows < SUPPORTED_WINDOWS else f"{SUPPORTED_FACTOR}x"
        return "caution", text + f" A full grade needs {missing}."
    if windows < CAUTION_WINDOWS:
        return "not_supported", text + f" That is too little history: at least {CAUTION_WINDOWS} windows are needed."
    return "not_supported", text + f" That is further off than the limit of {CAUTION_FACTOR:g}x."


ONE, MANY = "One-GPU jobs", "Multi-GPU jobs"


def by_size(jobs: list[int], real: list[float], replayed: list[float]) -> list[dict]:
    """Average waits, recorded beside replayed, from totals in hours for one-GPU and multi-GPU jobs."""
    return [{"who": who, "jobs": n, "real_h": a / n, "replayed_h": b / n, "factor": error_factor(b / n * 3600, a / n * 3600)}
            for who, n, a, b in ((ONE, jobs[0], real[0], replayed[0]), (MANY, jobs[1], real[1], replayed[1]),
                                 ("All jobs", sum(jobs), sum(real), sum(replayed))) if n]


def grade(ready: Ready, gpus: int, policy: str) -> dict:
    """Replay consecutive 28 day windows under the policy the pool is said to run."""
    def result(verdict, reason, windows=(), factor=None, zero=None):
        return {"grade": verdict, "label": LABELS[verdict], "reason": reason, "windows": list(windows), "median_factor": factor,
                "median_zero_factor": zero, "note": DISCLAIMER, "by_size": by_size(jobs, real, replayed)}

    jobs, real, replayed = [0, 0], [0.0, 0.0], [0.0, 0.0]
    if not ready.has_starts:
        return result("not_supported", "The log has no start times, so past waits are unknown.")
    begin = ready.log.origin
    end = begin + ready.log.weeks * WEEK
    if policy == "easy" and ready.history_estimates:
        begin += WINDOW               # the first jobs have no history to estimate from
    windows = []
    while begin + WINDOW <= end:
        b = replay_window(ready.records, begin, begin + WINDOW, gpus, policy)
        for gpus_, a, s in zip(b.gpus, b.recorded, b.simulated):
            jobs[gpus_ > 1] += 1
            real[gpus_ > 1] += a / 3600
            replayed[gpus_ > 1] += s / 3600
        if b.simulated:
            simulated, recorded = mean(b.simulated), mean(b.recorded)
            windows.append({"begin": begin, "jobs": len(b.recorded), "recorded_h": recorded / 3600, "simulated_h": simulated / 3600,
                            "factor": error_factor(simulated, recorded), "zero_factor": error_factor(0, recorded)})
        begin += WINDOW
    factor = median(w["factor"] for w in windows) if windows else None
    zero = median(w["zero_factor"] for w in windows) if windows else None
    verdict, reason = decide(len(windows), factor, zero)
    return result(verdict, reason, windows, factor, zero)
