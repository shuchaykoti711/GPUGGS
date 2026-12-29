"""Reads summary.json from Intelligence Per Watt (`ipw run` or `ipw bench`) into rows for modelchoice.

Field names were checked against their exporter at commit 4f2a441. A missing number stays missing, with a note. It never
becomes zero.
"""
from __future__ import annotations

import json
from math import isfinite

from .modelchoice import FEW_TASKS, MOST_MODELS


class SummaryProblem(ValueError):
    """The file cannot be used. The message says why."""


def _digits(x: float) -> float:
    return float(f"{x:.6g}")


def _count(totals: dict, key: str) -> int:
    x = totals.get(key)
    if isinstance(x, bool) or not isinstance(x, int) or x < 0:
        raise SummaryProblem(f"totals.{key} is missing or is not a count.")
    return x


def _total(totals: dict, key: str) -> float | None:
    x = totals.get(key)
    if x is None:
        return None
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x) or x < 0:
        raise SummaryProblem(f"totals.{key} is not a usable number.")
    return x


def _measured(data: dict, key: str, total: float | None, queries: int) -> int:
    """How many tasks are in a total. Their exporter skips tasks without a value, so total / average gives the count."""
    stats = data.get("statistics")
    row = stats.get(key) if isinstance(stats, dict) else None
    mean = row.get("avg") if isinstance(row, dict) else None
    if not total or isinstance(mean, bool) or not isinstance(mean, (int, float)) or mean <= 0:
        return queries       # nothing to compare with, as when only the whole run was measured
    return round(total / mean)


def _lowest(data: dict, key: str) -> float | None:
    """The smallest value any task had, when the file says."""
    stats = data.get("statistics")
    row = stats.get(key) if isinstance(stats, dict) else None
    x = row.get("min") if isinstance(row, dict) else None
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def read_summary(text: str) -> dict:
    """One model's row, what the file said about its test, and notes on what is missing."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise SummaryProblem("This file is not valid JSON.") from None
    if not isinstance(data, dict):
        raise SummaryProblem("This is not a summary.json from ipw.")
    if not isinstance(data.get("totals"), dict):
        if "profiler_config" in data or "total_queries" in data:
            raise SummaryProblem("This file is from ipw profile, which records no results. Use the one from ipw run or ipw bench.")
        raise SummaryProblem("This is not a summary.json from ipw run or ipw bench: totals is missing.")
    totals, notes = data["totals"], []
    config = data["config"] if isinstance(data.get("config"), dict) else {}
    queries, resolved = _count(totals, "queries"), _count(totals, "resolved")
    if not queries:
        raise SummaryProblem("The file has no tasks in it.")
    if resolved > queries:
        raise SummaryProblem("The file says more tasks succeeded than were run.")
    word = lambda key: config[key].strip() if isinstance(config.get(key), str) else ""
    model, dataset = word("model"), word("dataset")
    if not model:
        notes.append("The model's name is missing. Enter it.")

    success, accuracy = resolved / queries, _total(totals, "accuracy")
    if accuracy is not None and abs(accuracy - success) > 5e-4:
        notes.append(f"Success rate is {success:.1%}. IPW reports {accuracy:.1%} because it leaves out tasks it could not score. "
                     "Here they count as failures.")

    concurrency = config.get("concurrency")
    known = isinstance(concurrency, int) and not isinstance(concurrency, bool)
    alone, overlapped = known and concurrency == 1, known and concurrency > 1

    gpu, cpu = _total(totals, "gpu_energy_joules"), _total(totals, "cpu_energy_joules")
    whole_run = isinstance(data.get("bench_telemetry"), dict)
    metered = min(_measured(data, "gpu_energy_joules", gpu, queries), _measured(data, "cpu_energy_joules", cpu, queries))
    energy = None
    if gpu is None:
        notes.append("Energy is missing, as it is for cloud models. Enter it, or leave it blank to turn the energy limit off.")
    elif cpu is None:
        notes.append(f"CPU energy is missing, so energy is blank. GPUs alone used {gpu / queries / 1000:.4g} kJ per task.")
    elif not gpu or not cpu or 0 in (_lowest(data, "gpu_energy_joules"), _lowest(data, "cpu_energy_joules")):
        notes.append("Energy is blank because the file has a reading of 0 joules. Running a task always uses some, so a meter failed.")
    elif metered < queries:
        notes.append(f"Energy was measured on {metered} of {queries} tasks, so it is blank. The total would be too low.")
    elif not alone and not whole_run:
        why = f"{concurrency} tasks ran at once" if overlapped else "the file does not say whether tasks overlapped"
        notes.append(f"Energy is blank because {why}. Each task's energy is the whole machine's while it ran, so overlapping tasks "
                     "count it more than once. Enter the energy of the whole run divided by the number of tasks.")
    else:
        energy = _digits((gpu + cpu) / queries / 1000)

    dollars, seconds = _total(totals, "cost_usd"), _total(totals, "wall_clock_s")
    priced = _measured(data, "cost_usd", dollars, queries)
    cost = None if not dollars or priced < queries else _digits(dollars / queries)
    if dollars is None:
        notes.append("Cost is missing. Enter it, or enter the time per task and a price per hour.")
    elif not dollars:
        notes.append("The file says the run cost $0, which usually means no price was set, so cost is blank. Enter 0 if it was free.")
    elif cost is None:
        notes.append(f"Cost was recorded on {priced} of {queries} tasks, so it is blank. The total would be too low.")

    if not alone:
        why = f"{concurrency} tasks ran at once" if overlapped else "the file does not say whether tasks overlapped"
        notes.append(f"Machine time is blank because {why}. Enter the time from start to finish, divided by {queries} tasks.")
    elif not seconds:
        notes.append("Machine time is missing. Enter it if machine-hours matter.")
    if queries < FEW_TASKS:
        notes.append(f"Only {queries} tasks were run, so the success rate gets a 90% range.")
    row = {"name": model, "machine": "", "success": _digits(success), "cost": cost, "energy_kj": energy,
           "seconds": _digits(seconds / queries) if alone and seconds else None, "tested": queries}
    return {"row": row, "dataset": dataset, "queries": queries, "resolved": resolved, "notes": notes}


def read_summaries(files: list[dict]) -> dict:
    """Read several files. One bad file does not stop the others."""
    read, problems = [], []
    for file in files:
        try:
            if len(read) == MOST_MODELS:
                raise SummaryProblem(f"Only {MOST_MODELS} models fit. This file was left out.")
            read.append({"file": file["name"], **read_summary(file["text"])})
        except SummaryProblem as problem:
            problems.append({"file": file["name"], "message": str(problem)})
    warnings = []
    datasets, counts = {r["dataset"] or "not named" for r in read}, {r["queries"] for r in read}
    if len(datasets) > 1:
        warnings.append(f"These runs used different datasets: {', '.join(sorted(datasets))}. Success rates may not be comparable.")
    if len(counts) > 1:
        warnings.append(f"These runs had different numbers of tasks: {', '.join(map(str, sorted(counts)))}.")
    if any(r["row"]["energy_kj"] is not None for r in read):
        warnings.append("Energy here covers GPUs and CPU. It leaves out memory, which the published example includes.")
    return {"models": read, "problems": problems, "warnings": warnings}
