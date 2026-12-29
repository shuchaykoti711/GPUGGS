"""Read job logs from CSV or Slurm's sacct. Text in, checked jobs out. Bad rows are counted, never fatal."""
from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from hashlib import sha256
from math import isfinite

from .backtest import Record, with_history_estimates
from .demand import MIN_WEEKS, full_weeks
from .job import Job
from .jobstats import summary
from .study import Log

DAY = 86400
MAX_CHARS, MAX_ROWS = 200_000_000, 1_000_000
MAX_RUNTIME, MAX_GPUS = 3650 * DAY, 100_000      # beyond this a row is a mistake, not a job
MAX_UNUSABLE = .10          # share of GPU-hours that may be dropped before the import stops
SACCT = ("sacct -a -X -P -S 2026-01-01 -E 2026-07-01 "
         "--format=JobIDRaw,User,Account,Partition,QOS,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES")
SACCT_JOBSTATS = SACCT + ",AdminComment"        # for sites where Jobstats writes its summary there
NOT_FINISHED = ("RUNNING", "PENDING", "SUSPENDED", "REQUEUED", "RESIZING")


class ImportProblem(ValueError):
    """The file cannot be used. The message says why, in words for the person who picked it."""


@dataclass(frozen=True, slots=True)
class Row:
    submit: float
    start: float | None
    runtime: float
    gpus: int
    user: str              # hashed
    limit: float | None
    partition: str
    usage: tuple[float, float | None] | None = None     # percent of compute and of memory used
    memory: tuple[float, float | None] | None = None    # peak GB used on one GPU, and the GB that GPU has


@dataclass(slots=True)
class Loss:
    """Rows of one partition that cannot be used."""
    reasons: Counter = field(default_factory=Counter)
    work: float = 0        # GPU-seconds, where known
    unknown: int = 0       # rows whose GPU-seconds cannot be read

    def add(self, reason: str, work: float | None) -> None:
        if work is not None and not 0 <= work <= MAX_RUNTIME * MAX_GPUS:
            work = None
        self.reasons[reason] += 1
        self.work += work or 0
        self.unknown += work is None


@dataclass(slots=True)
class RawLog:
    format: str
    rows: list[Row] = field(default_factory=list)
    read: int = 0
    losses: dict[str, Loss] = field(default_factory=dict)      # by partition, "" when it cannot be read
    naive_times: bool = False
    milliseconds: bool = False

    @property
    def dropped(self) -> Counter:
        return self.lost(*self.losses).reasons

    @property
    def unknown_work(self) -> int:
        return self.lost(*self.losses).unknown

    def lost(self, *partitions: str) -> Loss:
        """Losses of these partitions together."""
        found = [self.losses[p] for p in partitions if p in self.losses]
        return Loss(sum((x.reasons for x in found), Counter()), sum(x.work for x in found), sum(x.unknown for x in found))

    @property
    def partitions(self) -> list[dict]:
        jobs, work = Counter(), Counter()
        for r in self.rows:
            jobs[r.partition] += 1
            work[r.partition] += r.gpus * r.runtime / 3600
        return [{"name": p, "jobs": n, "gpu_hours": round(work[p], 1)} for p, n in jobs.most_common()]

    def peak(self, partition: str | None = None) -> int | None:
        """Most GPUs in use at once. None without start times."""
        rows = [r for r in self.rows if partition in (None, r.partition)]
        if not rows or any(r.start is None for r in rows):
            return None
        changes = sorted([(r.start + r.runtime, -r.gpus) for r in rows] + [(r.start, r.gpus) for r in rows])
        used = top = 0
        for _, change in changes:     # at equal times, jobs that end come first
            used += change
            top = max(top, used)
        return top


@dataclass(frozen=True, slots=True)
class Ready:
    """A log prepared for one pool."""
    records: list[Record]
    log: Log
    has_starts: bool
    history_estimates: bool
    quality: dict
    usage: dict[int, tuple[float, float | None]]        # by id of the record, only where known
    peaks: dict[int, float] = field(default_factory=dict)       # peak GB of GPU memory, the same way
    gpu_gb: float | None = None                         # memory of one GPU, when the log says


def gpus_in(tres: str) -> int:
    """GPUs in a Slurm TRES string. The total wins over per-type counts, which repeat it."""
    total, typed = None, 0
    for part in tres.split(","):
        name, _, value = part.strip().partition("=")
        if name == "gres/gpu":
            total = int(value)
        elif name.startswith("gres/gpu:"):
            typed += int(value)
    return typed if total is None else total


def seconds_of_limit(text: str) -> float | None:
    m = re.fullmatch(r"(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)", text.strip())
    if not m:
        return None
    d, h, minutes, s = (int(x or 0) for x in m.groups())
    return (d * DAY + h * 3600 + minutes * 60 + s) or None


def _moment(text: str, log: RawLog) -> float | None:
    """Seconds since 1970, or None when the field is empty or Unknown."""
    text = (text or "").strip()
    if text.lower() in ("", "unknown", "none", "nan", "null"):
        return None
    try:
        x = float(text)
    except ValueError:
        when = datetime.fromisoformat(text[:-1] + "+00:00" if text[-1:] in "Zz" else text)
        if when.tzinfo is None:
            log.naive_times = True
            when = when.replace(tzinfo=timezone.utc)
        return when.timestamp()
    if not isfinite(x):
        raise ValueError("not a time")
    if x > 1e11:
        log.milliseconds = True
        raise ValueError("milliseconds")
    return x


def _hash(user: str) -> str:
    return sha256(user.encode()).hexdigest()[:12]


def _positive_whole(text: str) -> int:
    x = float(text)
    if not isfinite(x) or x < 0 or int(x) != x:
        raise ValueError("not a whole number")
    return int(x)


def _between(start: float | None, end: float | None) -> float | None:
    """Run time from the two moments, for a log without a run time column. None when one is missing."""
    if start is None or end is None:
        return None
    if end < start:
        raise ValueError("ends before it starts")
    return end - start


def _slurm(r: dict, log: RawLog):
    """A Row, or the reason to drop it with the GPU-seconds lost."""
    if "." in (r.get("JobIDRaw") or ""):
        return "job step", 0
    gpus = gpus_in(r["AllocTRES"] or "")
    if not gpus:
        return "no GPUs", 0
    state = (r.get("State") or "").upper()
    start = _moment(r.get("Start"), log)
    runtime = float(r["ElapsedRaw"] or 0) if "ElapsedRaw" in r else _between(start, _moment(r["End"], log))
    if state.startswith(NOT_FINISHED):
        return "still running", None if runtime is None else gpus * runtime
    if start is None and "Start" in r:
        return "never started", 0
    if runtime is None:
        return "still running", None
    if runtime <= 0:
        return "zero runtime", 0
    submit = _moment(r.get("Eligible"), log)
    if submit is None:
        submit = _moment(r.get("Submit"), log)
    return Row(submit, start, runtime, gpus, _hash(r.get("User") or ""), seconds_of_limit(r.get("Timelimit") or ""),
               (r.get("Partition") or "").strip(), *summary((r.get("AdminComment") or "").strip()))


def _csv(r: dict, log: RawLog):
    gpus = _positive_whole(r["gpus"])
    if not gpus:
        return "no GPUs", 0
    start = _moment(r.get("start"), log)
    runtime = float(r["runtime_s"] or 0) if "runtime_s" in r else _between(start, _moment(r["end"], log))
    if (r.get("state") or "").upper().startswith(NOT_FINISHED):
        return "still running", None if runtime is None else gpus * max(runtime, 0)
    if start is None and "start" in r:
        return "never started", 0
    if runtime is None:
        return "still running", None
    if runtime <= 0:
        return "zero runtime", 0
    limit = float(r.get("estimate_s") or 0)
    limit = limit if limit > 0 and isfinite(limit) else None
    return Row(_moment(r["submit"], log), start, runtime, gpus, _hash(r.get("user") or ""), limit, "", _use(r), _peak(r))


def _use(r: dict) -> tuple[float, float | None] | None:
    """The gpu_util and gpu_mem columns, in percent. Anything else is unknown, never zero."""
    def percent(name):
        try:
            x = float(r.get(name) or "nan")
        except ValueError:
            return None
        return x if 0 <= x <= 100 else None
    return None if percent("gpu_util") is None else (percent("gpu_util"), percent("gpu_mem"))


def _peak(r: dict) -> tuple[float, None] | None:
    """The gpu_mem_gb column: the most memory the job had in use on one GPU, in GB."""
    try:
        x = float(r.get("gpu_mem_gb") or "nan")
    except ValueError:
        return None
    return (x, None) if 0 <= x <= 100_000 else None


def _sane(r: Row) -> bool:
    return r.submit is not None and r.runtime <= MAX_RUNTIME and r.gpus <= MAX_GPUS and (r.start is None or r.start >= r.submit)


def _work(r: dict, slurm: bool) -> float | None:
    """GPU-seconds of a row that failed for another reason."""
    try:
        x = gpus_in(r["AllocTRES"]) * float(r["ElapsedRaw"]) if slurm else _positive_whole(r["gpus"]) * float(r["runtime_s"])
        return x
    except (KeyError, TypeError, ValueError):
        return None


def _lines(text: str) -> Iterator[str]:
    """Lines without NUL bytes, which some Python versions refuse, one at a time to save memory."""
    at = 0
    while at < len(text):
        end = text.find("\n", at)
        end = len(text) if end < 0 else end + 1
        yield text[at:end].replace("\0", "").replace("\r\n", "\n")
        at = end


def read_log(text: str, *, max_chars: int = MAX_CHARS, max_rows: int = MAX_ROWS) -> RawLog:
    """Parse a CSV or sacct export. The header decides which."""
    if len(text) > max_chars:
        raise ImportProblem(f"The file is over the limit of {max_chars // 1_000_000} million characters. Export a shorter period.")
    text = text.removeprefix("\ufeff").lstrip()
    if not text:
        raise ImportProblem("The file is empty.")
    slurm = "|" in text.split("\n", 1)[0]
    reader = csv.reader(_lines(text), delimiter="|", quoting=csv.QUOTE_NONE) if slurm else csv.reader(_lines(text))
    names = [n.strip() if slurm else n.strip().lower() for n in next(reader)]
    time, start, end = ("ElapsedRaw", "Start", "End") if slurm else ("runtime_s", "start", "end")
    needed = (*([] if {start, end} <= set(names) else [time]), "AllocTRES" if slurm else "gpus")
    needed = needed if slurm else ("submit", *needed)
    missing = [n for n in needed if n not in names]
    if slurm and not {"Submit", "Eligible"} & set(names):
        missing.append("Submit")
    if missing:
        raise ImportProblem(f"The header has no column named {', '.join(missing)}. "
                            + ("Use the sacct command shown." if slurm else
                               "Needed: submit, gpus, and either runtime_s or both start and end."))
    log, convert = RawLog("slurm" if slurm else "csv"), _slurm if slurm else _csv
    while True:
        try:
            values = next(reader)
        except StopIteration:
            break
        except csv.Error:
            values = ["unreadable"]
        if not any(v.strip() for v in values):
            continue
        log.read += 1
        if log.read > max_rows:
            raise ImportProblem(f"The file is over the limit of {max_rows:,} rows. Export a shorter period.")
        r = dict(zip(names, values))
        place = (r.get("Partition") or "").strip() if slurm else ""
        try:
            if len(values) < len(names):
                raise ValueError("too few columns")
            got = convert(r, log)
            if isinstance(got, Row) and not _sane(got):
                raise ValueError("no usable times")
        except (ValueError, OverflowError, OSError):
            got = "unreadable row", _work(r, slurm)
        if isinstance(got, Row):
            log.rows.append(got)
        else:
            log.losses.setdefault(place, Loss()).add(*got)
    return log


def prepare(log: RawLog, gpus: int, partition: str | None = None) -> Ready:
    """Pick the partition, fill in estimates, and check that enough of the log is usable."""
    if gpus < 1:
        raise ImportProblem("The pool needs at least 1 GPU.")
    names = [p["name"] for p in log.partitions]
    if partition is None and len(names) > 1:
        raise ImportProblem(f"The log has {len(names)} partitions. Pick the one that matches the pool.")
    if partition is not None and partition not in names:
        raise ImportProblem(f"The log has no partition named {partition!r}.")
    if not log.rows:
        if log.milliseconds:
            raise ImportProblem("The times look like milliseconds. Use seconds since 1970 or ISO 8601.")
        why = "; ".join(f"{k}: {n}" for k, n in log.dropped.items())
        raise ImportProblem("The file has no jobs that can be used." + (f" Dropped rows: {why}." if why else ""))
    rows = sorted((r for r in log.rows if partition in (None, r.partition)), key=lambda r: r.submit)
    fits = [r for r in rows if r.gpus <= gpus]
    work = lambda rs: sum(r.gpus * r.runtime for r in rs)
    loss = log.lost(*{rows[0].partition, ""})        # other partitions say nothing about this pool
    dropped = dict(loss.reasons)
    if len(fits) < len(rows):
        dropped["larger than the pool"] = len(rows) - len(fits)
    # Rows whose size cannot be read are assumed to be average ones.
    lost = loss.work + loss.unknown * work(rows) / len(rows) + work(rows) - work(fits)
    share = lost / (work(fits) + lost)
    if share > MAX_UNUSABLE or not fits:
        reasons = "; ".join(f"{k}: {n}" for k, n in dropped.items())
        raise ImportProblem(f"{share:.0%} of the GPU-hours in this log cannot be used, and the limit is {MAX_UNUSABLE:.0%}. "
                            f"Dropped rows: {reasons}. Check the pool size and the export.")

    has_starts = all(r.start is not None for r in fits)
    records = [Record(Job(r.submit, r.runtime, r.gpus, r.limit, r.user), r.submit if r.start is None else r.start) for r in fits]
    guessed = with_history_estimates(records)
    records = [g if r.limit is None else replace(g, job=replace(g.job, estimate=r.limit)) for r, g in zip(fits, guessed)]
    from_limits = sum(r.limit is not None for r in fits)

    first, last = fits[0].submit, fits[-1].submit
    origin = first // DAY * DAY                      # whole days, so a log of 28 days has 4 weeks
    weeks = full_weeks(origin, (last // DAY + 1) * DAY)
    warnings = []
    if log.naive_times:
        warnings.append("Times have no timezone and are read as one clock. "
                        "Around daylight saving changes, waits can be off by an hour.")
    if not has_starts:
        warnings.append("There are no start times, so past waits cannot be checked.")
    if from_limits < len(fits):
        warnings.append(f"{len(fits) - from_limits} jobs have no time limit. "
                        "Their runtime estimate comes from each user's earlier jobs.")
    if weeks < MIN_WEEKS:
        warnings.append(f"The log covers {weeks} full weeks. Results need at least {MIN_WEEKS} and are for exploration only.")
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    quality = {"format": log.format, "rows_read": len(rows) + loss.reasons.total(), "rows_kept": len(fits), "dropped": dropped,
               "gpu_hours_kept": round(work(fits) / 3600, 1), "gpu_hours_dropped_share": round(share, 4),
               "first": iso(first), "last": iso(last),
               "full_weeks": weeks, "users": len({r.user for r in fits}), "partition": partition, "peak_gpus": log.peak(partition),
               "estimates_from_limits": from_limits, "estimates_from_history": len(fits) - from_limits, "warnings": warnings,
               "hash": sha256(repr([(r.submit, r.start, r.runtime, r.gpus, r.limit) for r in fits]).encode()).hexdigest()[:12]}
    used = {id(record): r.usage for r, record in zip(fits, records) if r.usage}
    peaks = {id(record): r.memory[0] for r, record in zip(fits, records) if r.memory}
    sizes = Counter(r.memory[1] for r in fits if r.memory and r.memory[1])
    return Ready(records, Log(tuple(r.job for r in records), origin, weeks), has_starts, from_limits < len(fits), quality, used,
                 peaks, sizes.most_common(1)[0][0] if sizes else None)
