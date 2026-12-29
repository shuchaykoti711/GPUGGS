"""Read job logs from CSV or Slurm's sacct. Text in, checked jobs out. Bad rows are counted, never fatal."""
from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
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
         "--format=JobIDRaw,User,Account,Partition,QOS,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES,ReqTRES")
SACCT_JOBSTATS = SACCT + ",AdminComment"        # for sites where Jobstats writes its summary there
NOT_FINISHED = ("RUNNING", "SUSPENDED", "REQUEUED", "RESIZING")
SLICE = re.compile(r"(?:\d+c\.)?\d+g\.\d+gb(?:\.me|\+me)?")      # a MIG profile, such as 1g.10gb
ALL = "all"                 # in place of a GPU type: every type in one pool, on purpose
# Why a row is left out, in words for the list on every page.
LEFT_OUT = {"never started": "cancelled or ended before they started", "still in line": "still waiting in line",
            "no GPUs": "no GPU, CPU only", "job step": "steps of a job already counted"}
# Other names for the columns of a CSV, tried in this order. Run times are only taken from names that say seconds.
OTHER_NAMES = {
    "job_id": ("jobid", "id", "job", "job_name", "name"),
    "submit": ("submit_time", "submitted_at", "submitted", "submission_time", "queued_at", "enqueued_at", "created_at", "created",
               "creation_time", "creation_timestamp", "creationtimestamp"),
    "start": ("start_time", "started_at", "started", "starttime", "begin_time"),
    "end": ("end_time", "ended_at", "ended", "endtime", "finished_at", "finish_time", "finished", "completed_at", "completion_time",
            "completiontime", "stopped_at"),
    "runtime_s": ("runtime_seconds", "run_time_s", "duration_s", "duration_seconds", "elapsed_s", "elapsed_seconds", "elapsedraw"),
    "gpus": ("gpu_count", "num_gpus", "n_gpus", "ngpus", "gpu_num", "number_of_gpus", "gpus_requested", "requested_gpus",
             "gpu_request"),
    "user": ("username", "user_name", "user_id", "owner", "submitter", "namespace"),
    "estimate_s": ("time_limit_s", "timelimit_s", "limit_s", "walltime_s"),
    "state": ("status", "phase"),
    "gpu_type": ("gpu_model", "gpu_kind", "gpu_name", "accelerator_type"),
}


class ImportProblem(ValueError):
    """The file cannot be used. The message says why, in words for the person who picked it."""


class Choice(ImportProblem):
    """The log holds more than one pool, and the person has to say which one is meant."""

    def __init__(self, words: str, what: str, options: list[tuple[str, int]]) -> None:
        super().__init__(words)
        self.what, self.options = what, options         # partition, gpu_type or slices. Each option with its jobs


class Columns(ImportProblem):
    """Columns are missing under any known name. The person can say which ones they are."""

    def __init__(self, words: str, found: list[str], missing: list[str]) -> None:
        super().__init__(words)
        self.found, self.missing = found, missing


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
    kind: str = ""                                      # GPU type, or the slice of a GPU. Empty when the log does not say


@dataclass(frozen=True, slots=True)
class GaveUp:
    """A job that never started. It is never replayed, and has no run time."""
    partition: str
    kind: str
    waited: float | None        # seconds until it ended, where the log says when
    gpus: int | None
    cancelled: bool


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
    losses: dict[tuple[str, str], Loss] = field(default_factory=dict)      # by partition and GPU type, "" when unknown
    gave_up: list[GaveUp] = field(default_factory=list)
    set_aside: Counter = field(default_factory=Counter)        # usable rows left out by choice, with the reason
    renamed: dict[str, str] = field(default_factory=dict)      # columns read under another name
    naive_times: bool = False
    milliseconds: bool = False

    @property
    def dropped(self) -> Counter:
        return self.lost().reasons

    @property
    def unknown_work(self) -> int:
        return self.lost().unknown

    def lost(self) -> Loss:
        """All losses together."""
        found = self.losses.values()
        return Loss(sum((x.reasons for x in found), Counter()), sum(x.work for x in found), sum(x.unknown for x in found))

    @property
    def partitions(self) -> list[dict]:
        jobs, work = Counter(), Counter()
        for r in self.rows:
            jobs[r.partition] += 1
            work[r.partition] += r.gpus * r.runtime / 3600
        return [{"name": p, "jobs": n, "gpu_hours": round(work[p], 1)} for p, n in jobs.most_common()]

    def kinds(self, partition: str | None = None) -> Counter:
        """Jobs of each GPU type and slice that the log names."""
        return Counter(r.kind for r in self.rows if r.kind and partition in (None, r.partition))

    def only(self, partition: str | None = None, gpu_type: str | None = None, no_slices: bool = False) -> RawLog:
        """The rows of one pool. Raises Choice when the log holds several and nobody said which."""
        names = {p["name"]: p["jobs"] for p in self.partitions}
        count = lambda x: ", ".join(f"{k or '(no name)'} ({n:,} jobs)" for k, n in x.items())
        if partition is None and len(names) > 1:
            raise Choice(f"The log has {len(names)} partitions: {count(names)}. Pick the one that matches the pool.",
                         "partition", list(names.items()))
        if partition is not None and partition not in names:
            raise ImportProblem(f"The log has no partition named {partition!r}. It has {count(names) or 'none'}.")
        kinds = self.kinds(partition)
        cut = Counter({k: n for k, n in kinds.items() if SLICE.search(k)})
        types = Counter({k: n for k, n in kinds.items() if k not in cut})
        if cut and not no_slices:
            n = cut.total()
            raise Choice(f"{n:,} job{'s use' if n > 1 else ' uses'} a slice of a GPU: {count(dict(cut.most_common()))}. "
                         "Slices are not modeled, and counting each as a whole GPU would be wrong. Leave those jobs out to go on, and "
                         "count only the GPUs that are not cut into slices as the pool.", "slices", cut.most_common())
        if len(types) > 1 and gpu_type is None:
            raise Choice(f"The log has {len(types)} GPU types: {count(dict(types.most_common()))}. G-PUGGs models one pool of the "
                         "same GPU. Pick one type, or combine them on purpose.", "gpu_type", types.most_common())
        if gpu_type not in (None, ALL) and gpu_type not in types:
            raise ImportProblem(f"The log has no GPU type named {gpu_type!r}. It has {count(dict(types.most_common())) or 'none'}.")
        here = lambda x: partition in (None, x.partition)
        mine = lambda kind: kind not in cut if gpu_type in (None, ALL) else kind == gpu_type
        aside = Counter()
        for r in self.rows:
            if here(r) and not mine(r.kind):
                aside["on a slice of a GPU" if r.kind in cut else f"on {r.kind} GPUs" if r.kind else "GPU type not named"] += 1
        # A partition or type that could not be read may belong here.
        near = lambda place, kind: (partition is None or place in (partition, "")) and (not kind or mine(kind))
        return replace(self, rows=[r for r in self.rows if here(r) and mine(r.kind)], set_aside=aside,
                       losses={k: x for k, x in self.losses.items() if near(*k)},
                       gave_up=[x for x in self.gave_up if near(x.partition, x.kind)])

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


def kind_in(tres: str) -> str:
    """The GPU type a Slurm TRES string names, or the slice. Empty when it names none."""
    names = {part.strip().partition("=")[0].removeprefix("gres/gpu:") for part in tres.split(",")
             if part.strip().startswith("gres/gpu:") and part.partition("=")[2].strip() not in ("", "0")}
    return "+".join(sorted(names))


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
    """A Row, or the reason to drop it with the GPU-seconds lost and the GPU type."""
    if "." in (r.get("JobIDRaw") or ""):
        return "job step", 0
    given, asked = r["AllocTRES"] or "", r.get("ReqTRES") or ""
    gpus, kind = gpus_in(given), kind_in(given)
    state = (r.get("State") or "").upper()
    start = _moment(r.get("Start"), log)
    runtime = float(r["ElapsedRaw"] or 0) if "ElapsedRaw" in r else _between(start, _moment(r["End"], log))
    waiting = state.startswith("PENDING")
    # Old versions of Slurm give a job that was cancelled in line a start, equal to its end.
    if waiting or (not state.startswith(NOT_FINISHED) and "Start" in r and (start is None or (not given and not runtime))):
        want, kind = gpus or gpus_in(asked), kind or kind_in(asked)
        if not want and (given or asked):
            return "no GPUs", 0
        if waiting:
            return "still in line", 0, kind
        submit, end = _moment(r.get("Eligible"), log), _moment(r.get("End"), log)
        submit = _moment(r.get("Submit"), log) if submit is None else submit
        waited = None if submit is None or end is None else max(0.0, end - submit)
        log.gave_up.append(GaveUp((r.get("Partition") or "").strip(), kind, waited, want or None, state.startswith("CANCELLED")))
        return "never started", 0, kind
    if not gpus:
        return "no GPUs", 0
    if state.startswith(NOT_FINISHED):
        return "still running", None if runtime is None else gpus * runtime, kind
    if runtime is None:
        return "still running", None, kind
    if runtime <= 0:
        return "zero runtime", 0, kind
    submit = _moment(r.get("Eligible"), log)
    if submit is None:
        submit = _moment(r.get("Submit"), log)
    return Row(submit, start, runtime, gpus, _hash(r.get("User") or ""), seconds_of_limit(r.get("Timelimit") or ""),
               (r.get("Partition") or "").strip(), *summary((r.get("AdminComment") or "").strip()), kind)


def _csv(r: dict, log: RawLog):
    gpus, kind, state = _positive_whole(r["gpus"]), (r.get("gpu_type") or "").strip(), (r.get("state") or "").strip().upper()
    if not gpus:
        return "no GPUs", 0
    start = _moment(r.get("start"), log)
    runtime = float(r["runtime_s"] or 0) if "runtime_s" in r else _between(start, _moment(r["end"], log))
    if state.startswith("PENDING"):
        return "still in line", 0, kind
    if state.startswith(NOT_FINISHED):
        return "still running", None if runtime is None else gpus * max(runtime, 0), kind
    if start is None and "start" in r:
        submit, end = _moment(r["submit"], log), _moment(r.get("end"), log)
        waited = None if submit is None or end is None else max(0.0, end - submit)
        log.gave_up.append(GaveUp("", kind, waited, gpus, state.startswith("CANCEL")))
        return "never started", 0, kind
    if runtime is None:
        return "still running", None, kind
    if runtime <= 0:
        return "zero runtime", 0, kind
    limit = float(r.get("estimate_s") or 0)
    limit = limit if limit > 0 and isfinite(limit) else None
    return Row(_moment(r["submit"], log), start, runtime, gpus, _hash(r.get("user") or ""), limit, "", _use(r), _peak(r), kind)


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


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _standard(names: list[str], columns: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """The header with the names used here, and which columns had another one. columns is what the person matched by hand."""
    out, plain, renamed = [n.strip().lower() for n in names], [_plain(n) for n in names], {}

    def take(want: str, at: int) -> None:
        renamed[want] = names[at].strip()
        out[at] = want

    for want, name in columns.items():
        if want not in OTHER_NAMES:
            raise ImportProblem(f"There is no column named {want!r} to match. Use {', '.join(OTHER_NAMES)}.")
        at = next((i for i, n in enumerate(names) if n.strip() == name.strip()), None)
        if at is None:
            raise ImportProblem(f"The file has no column named {name!r}. It has {', '.join(n.strip() for n in names)}.")
        if want in out:
            out[out.index(want)] += " (not used)"
        take(want, at)
    for want, others in OTHER_NAMES.items():
        if want not in out:
            at = next((plain.index(x) for x in (want, *others) if x in plain and out[plain.index(x)] not in OTHER_NAMES), None)
            if at is not None:
                take(want, at)
    return out, renamed


def header(text: str, columns: dict[str, str]) -> str:
    """The first line of a CSV with standard names, so that a file whose columns were matched by hand can be kept."""
    out = StringIO()
    csv.writer(out, lineterminator="").writerow(_standard(next(csv.reader(_lines(text.removeprefix("\ufeff").lstrip()))), columns)[0])
    return out.getvalue()


def read_log(text: str, *, max_chars: int = MAX_CHARS, max_rows: int = MAX_ROWS, columns: dict[str, str] | None = None) -> RawLog:
    """Parse a CSV or sacct export. The header decides which. columns gives the name in the file for some of the names used here."""
    if len(text) > max_chars:
        raise ImportProblem(f"The file is over the limit of {max_chars // 1_000_000} million characters. Export a shorter period.")
    text = text.removeprefix("\ufeff").lstrip()
    if not text:
        raise ImportProblem("The file is empty.")
    first = text.split("\n", 1)[0]
    if re.match(r"JobID(Raw)?\s{2,}\S", first) and "|" not in first and "," not in first:
        raise ImportProblem(f"This looks like sacct without -P. Run it again with -P. For example: {SACCT}")
    slurm = "|" in first
    reader = csv.reader(_lines(text), delimiter="|", quoting=csv.QUOTE_NONE) if slurm else csv.reader(_lines(text))
    found = [n.strip() for n in next(reader)]
    names, renamed = (found, {}) if slurm else _standard(found, columns or {})
    time, start, end = ("ElapsedRaw", "Start", "End") if slurm else ("runtime_s", "start", "end")
    needed = (*([] if {start, end} <= set(names) else [time]), "AllocTRES" if slurm else "gpus")
    needed = needed if slurm else ("submit", *needed)
    missing = [n for n in needed if n not in names]
    if slurm and not {"Submit", "Eligible"} & set(names):
        missing.append("Submit")
    if missing:
        words = f"The header has no column named {', '.join(missing)}. "
        if slurm:
            raise ImportProblem(words + "Use the sacct command shown.")
        raise Columns(f"{words}Needed: submit, gpus, and either runtime_s or both start and end. "
                      f"Columns found: {', '.join(found[:40])}.", found, missing)
    log, convert = RawLog("slurm" if slurm else "csv", renamed=renamed), _slurm if slurm else _csv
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
            reason, work, *kind = got
            log.losses.setdefault((place, kind[0] if kind else ""), Loss()).add(reason, work)
    return log


def _gave_up(jobs: list[GaveUp]) -> dict | None:
    """The jobs that never started. Their waiting is kept apart from that of the others, and they get no run time."""
    if not jobs:
        return None
    timed, sized = [x.waited / 3600 for x in jobs if x.waited is not None], [x.gpus for x in jobs if x.gpus]
    many = f"{len(jobs):,} job{'s were' if len(jobs) > 1 else ' was'}"
    words = f"{many} cancelled before starting" if all(x.cancelled for x in jobs) else f"{many} cancelled or ended before starting"
    if timed:
        some = "" if len(timed) == len(jobs) else f", counting the {len(timed):,} with an end time"
        words += f", after waiting {sum(timed):,.1f} hours in all{some}."
    else:
        words += ". The log has no end time for them, so how long they waited is unknown."
    words += " They are not in the replay or in the waiting shown here."
    if len(sized) < len(jobs):
        words += (f" {'Their' if not sized else f'For {len(jobs) - len(sized):,} the'} GPU count is unknown. "
                  "Add ReqTRES to the sacct command to see it.")
    else:
        words += f" They asked for {sum(sized):,} GPUs in all."
    return {"jobs": len(jobs), "timed": len(timed), "waited_h": round(sum(timed), 1) if timed else None,
            "gpus": sum(sized) if len(sized) == len(jobs) else None, "words": words}


def prepare(log: RawLog, gpus: int, partition: str | None = None, gpu_type: str | None = None, no_slices: bool = False) -> Ready:
    """Pick the pool, fill in estimates, and check that enough of the log is usable."""
    if gpus < 1:
        raise ImportProblem("The pool needs at least 1 GPU.")
    types = log.kinds(partition)
    log = log.only(partition, gpu_type, no_slices)
    if not log.rows:
        if log.milliseconds:
            raise ImportProblem("The times look like milliseconds. Use seconds since 1970 or ISO 8601.")
        why = "; ".join(f"{k}: {n}" for k, n in log.dropped.items())
        raise ImportProblem("The file has no jobs that can be used." + (f" Dropped rows: {why}." if why else ""))
    rows = sorted(log.rows, key=lambda r: r.submit)
    fits = [r for r in rows if r.gpus <= gpus]
    work = lambda rs: sum(r.gpus * r.runtime for r in rs)
    loss = log.lost()        # other partitions and GPU types say nothing about this pool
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
    mixed, combined = sorted(k for k in types if not SLICE.search(k)), None
    if gpu_type == ALL and len(mixed) > 1:
        combined = (f"{len(mixed)} GPU types are combined as if they were the same: {', '.join(mixed)}. A free GPU of one type may "
                    "not help a job that needs another, so these answers may be wrong.")
    elif gpu_type not in (None, ALL) and len(mixed) > 1:
        warnings.append(f"Only jobs on {gpu_type} GPUs are used, so the pool size must count only those. At most {log.peak()} were in "
                        "use at once.")
    elif gpu_type is None and mixed and (unnamed := sum(not r.kind for r in fits)):
        warnings.append(f"{unnamed:,} jobs do not say which GPU type they used. They are counted as {mixed[0]}.")
    if weeks < MIN_WEEKS:
        warnings.append(f"The log covers {weeks} full weeks. Results need at least {MIN_WEEKS} and are for exploration only.")
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    quality = {"format": log.format, "rows_read": len(rows) + loss.reasons.total(), "rows_kept": len(fits), "dropped": dropped,
               "gpu_hours_kept": round(work(fits) / 3600, 1), "gpu_hours_dropped_share": round(share, 4),
               "first": iso(first), "last": iso(last),
               "full_weeks": weeks, "users": len({r.user for r in fits}), "partition": partition, "peak_gpus": log.peak(),
               "gpu_type": gpu_type, "mixed": combined, "gave_up": _gave_up(log.gave_up),
               "left_out": [{"what": LEFT_OUT.get(k, k), "jobs": n} for k, n in [*dropped.items(), *log.set_aside.items()]],
               "renamed": log.renamed,
               "estimates_from_limits": from_limits, "estimates_from_history": len(fits) - from_limits, "warnings": warnings,
               "hash": sha256(repr([(r.submit, r.start, r.runtime, r.gpus, r.limit) for r in fits]).encode()).hexdigest()[:12]}
    used = {id(record): r.usage for r, record in zip(fits, records) if r.usage}
    peaks = {id(record): r.memory[0] for r, record in zip(fits, records) if r.memory}
    sizes = Counter(r.memory[1] for r in fits if r.memory and r.memory[1])
    return Ready(records, Log(tuple(r.job for r in records), origin, weeks), has_starts, from_limits < len(fits), quality, used,
                 peaks, sizes.most_common(1)[0][0] if sizes else None)
