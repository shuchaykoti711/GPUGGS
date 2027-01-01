"""Command line. The only module that touches files or reads the clock."""
from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .bridge import Session
from .diagnose import COULD, Diagnosis, caveats, holds, hurt_table, left, read_ask, sooner
from .diagnose import report as waiting_report
from .economics import ENOUGH
from .engine import POLICIES
from .fixcost import HOURS, OWNERSHIP, WAGE, cost
from .forecast import forecast
from .importer import ALL, SACCT_JOBSTATS, Choice, Columns, ImportProblem, RawLog, prepare, read_log
from .reliability import grade


class Problem(Exception):
    pass


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise Problem(f"Cannot read {path}: {error.strerror}") from None


FLAGS = {"partition": ("--partition", "PARTITION"), "gpu_type": ("--gpu-type", "TYPE"), "slices": ("--no-slices", "")}


def _log(args) -> RawLog:
    """The job log, once it is clear which pool in it is meant and how large that is."""
    columns = {}
    for text in args.column or []:
        name, _, found = text.partition("=")
        if not found:
            raise Problem(f"--column {text}: write it as NAME=COLUMN, such as submit=queued_since")
        columns[name] = found
    try:
        log = read_log(_read(args.log), columns=columns)
        if not log.rows:
            prepare(log, 1)
        mine = log.only(args.partition, args.gpu_type, args.no_slices)
    except Choice as problem:
        flag, value = FLAGS[problem.what]
        use = [f"{flag} {shlex.quote(name)}" for name, _ in problem.options] if value else [flag]
        use += [f"{flag} {ALL}   (combines them, and says what that can hide)"] if problem.what == "gpu_type" else []
        raise Problem(f"{args.log}: {problem}\n\nAdd one of these:\n" + "\n".join(f"  {x}" for x in use)) from None
    except Columns as problem:
        raise Problem(f"{args.log}: {problem}\nSay which is which, such as "
                      + " ".join(f"--column {x}=YOUR_COLUMN" for x in problem.missing)) from None
    except ImportProblem as problem:
        raise Problem(f"{args.log}: {problem}") from None
    if args.gpus is None:
        peak = mine.peak()
        raise Problem(f"{args.log}: say how many GPUs are in the pool, with --gpus N. " + (
            f"At most {peak} were in use at once in this log, so --gpus {peak} is a first guess. Check it, because the pool may have "
            "more."
            if peak else "The log has no start times, so there is no size to suggest."))
    return log


def _simulate(args) -> Session:
    session, text = Session(), _read(args.scenario)
    if args.jobs:
        problem = json.loads(session.read_log(_read(args.jobs)))["error"]
        if problem:
            raise Problem(f"{args.jobs}: {problem}")
    answer = json.loads(session.set_scenario(text))
    if answer["error"]:
        hint = ". Use --jobs FILE" if "import a job log" in answer["error"] else ""
        raise Problem(f"{args.scenario}: {answer['error']}{hint}")
    today = next((d.multiplier for d in session.study.scenario.demand if d.multiplier == 1), None)
    session.begin(answer["replicates"], today)
    show = sys.stderr.isatty()
    while step := session.step():
        if show:
            print(f"\rsimulating {step[0]}/{step[1]} ", end="", file=sys.stderr)
    if show:
        print(file=sys.stderr)
    return session


def check(args) -> None:
    try:
        ready = prepare(_log(args), args.gpus, args.partition, args.gpu_type, args.no_slices)
    except ImportProblem as problem:
        raise Problem(f"{args.log}: {problem}") from None
    q, g = ready.quality, grade(ready, args.gpus, args.policy)
    print(f"{q['rows_kept']:,} of {q['rows_read']:,} rows used, {q['first']} to {q['last']}, {q['full_weeks']} full weeks")
    print(f"GPU-hours: {q['gpu_hours_kept']:,.0f} used, {q['gpu_hours_dropped_share']:.1%} dropped")
    for x in q["left_out"]:
        print(f"  left out: {left(x)}")
    if q["gave_up"]:
        print(f"  {q['gave_up']['words']}")
    if q["peak_gpus"]:
        print(f"Most GPUs in use at once: {q['peak_gpus']} (pool set to {args.gpus})")
    for warning in q["warnings"]:
        print(f"Note: {warning}")
    print(f"\n{g['label']}. {g['reason']}")
    for i, w in enumerate(g["windows"], 1):
        print(f"  window {i}: {w['jobs']:,} jobs, recorded {w['recorded_h']:.2f} h, simulated {w['simulated_h']:.2f} h, "
              f"off by {w['factor']:.2f}x")
    print(g["note"])


def diagnose(args) -> None:
    out = _output(args.output) if args.output else None
    if keep := args.save_forecast and Path(args.save_forecast):
        if keep.suffix.lower() != ".json":
            raise Problem("The forecast file must end in .json")
        if keep.exists():           # before the replay, and never over an earlier forecast
            raise Problem(f"{keep} is already there. Pick another name, so no earlier forecast is lost")
    before = []
    for text in args.before or []:
        day, _, size = text.partition("=")
        if not size.isdigit():
            raise Problem(f"--before {text}: write it as DATE=GPUS, such as 2026-05-10=56")
        before.append([day, int(size)])
    hours = {}
    for text in args.hours or []:
        fix, _, pair = text.partition("=")
        try:
            hours[fix] = [float(x) for x in pair.split(",")]
        except ValueError:
            raise Problem(f"--hours {text}: write it as FIX=SETUP,MONTHLY, such as idle=24,8") from None
    prices = {"wage": args.wage, "hours": hours, "enough": args.enough, "ownership": dict(OWNERSHIP)}
    if args.gpu_price is not None:
        prices["ownership"]["price"] = args.gpu_price
    try:
        cost([], prices)        # wrong prices stop here, before the replay
    except ValueError as problem:
        raise Problem(str(problem)) from None
    ask = {"gpus": args.gpus, "policy": args.policy, "partition": args.partition, "before": before,
           "gpu_type": args.gpu_type, "no_slices": args.no_slices,
           "slower": args.slower, "patience": args.patience,
           "gpu_gb": args.gpu_memory, "fill": args.memory_fill}
    # One number is used as it is. Two are the low and high guesses for a log without GPU use.
    for one, both, given in (("won_back", "idle_range", args.won_back), ("share", "share_range", args.share)):
        if given:
            ask |= {one: given[0]} if len(given) == 1 else {}
            ask[both] = [given[0], given[-1]]
    try:
        d = Diagnosis(_log(args), read_ask(ask))
    except ImportProblem as problem:
        raise Problem(f"{args.log}: {problem}") from None
    show = sys.stderr.isatty()
    for n, total in d.steps():
        if show:
            print(f"\rreplaying {n}/{total} ", end="", file=sys.stderr)
    if show:
        print(file=sys.stderr)
    view, name = d.view(), Path(args.log).stem
    costs = None
    if view["fixes"] and view["fixes"]["rows"]:
        costs = view["fixes"]["costs"] = cost(view["fixes"]["rows"] + view["fixes"]["could"], prices, view["fixes"]["tried"])
        view["fixes"]["answer"] = costs["answer"]
    if keep:
        try:
            _write(keep, forecast(view, date.today().isoformat()))
        except ImportProblem as problem:
            raise Problem(str(problem)) from None
    if out:
        _write(out, waiting_report(view, name, _form(out)))
        return
    why, match, fixes = view["why"], view["match"], view["fixes"]
    first = (why["answer"], fixes and fixes["answer"], *holds(costs), costs and costs["scope"], *caveats(view))
    print("\n".join(x for x in first if x))
    print(f"\nHow well this matches your cluster\n  {match['words'] if match else 'No period was long enough to replay.'}")
    print(f"  {view['limits'][0]}")
    print(f"\nWhy jobs waited, {why['first']} to {why['last']}")
    for r in why["by_size"]:
        print(f"  {r['who']:15} {r['waited_h']:10,.0f} h waited: {r['waited_h'] - r['free_h']:,.0f} h short of GPUs, "
              f"{r['free_h']:,.0f} h with enough free")
    held = why["held"]
    print(f"  {held['words']}\n  Next: {why['next']}" if held["known"] else f"  Next: {why['next']}")
    if why["left_out"]:
        print(f"  Left out: {'; '.join(map(left, why['left_out']))}.")
    if why["gave_up"]:
        print(f"  {why['gave_up']['words']}")
    for warning in view["warnings"]:
        print(f"  Note: {warning}")
    if fixes and fixes["rows"]:
        print(f"\nWhich fix would help most, over {fixes['periods']} period{'s' if fixes['periods'] > 1 else ''}")
        month = {r["id"]: f"${r['month']:,.0f} a month" for r in costs["rows"]}
        wide = max(len(r["name"]) for r in fixes["rows"])
        for r in fixes["rows"]:
            print(f"  {r['name']:{wide}} {sooner(r['total_h']):>14}   {r['words']:18} {month.get(r['id'], 'a ceiling'):>16}   "
                  f"worse in {r['worse']}")
            if r.get("range"):
                print(f"    {r['range']}")
        print("  Hours are the change in total time from submit to finish, waiting plus running, over all jobs.")
        print(f"  {costs['line']}\n  {costs['note']}".rstrip())
        print("\nWho waits longer")
        head, table = hurt_table(fixes)
        wides = [max(len(r[i]) for r in [head, *table]) for i in range(len(head))]
        print("\n".join("  " + "   ".join(f"{x:{n}}" for x, n in zip(r, wides)).rstrip() for r in [head, *table]))
        if fixes["could"]:
            print(f"\n{COULD}")
            for r in fixes["could"]:
                print(f"  {r['name']}, about {month[r['id']]}")
                for e in r["ends"]:
                    print(f"    {e['guess']}, a guess: {e['trade'] or e['words'] + ' waiting, ' + sooner(e['total_h'])}")
                    if e.get("range"):
                        print(f"      {e['range']}")
            print(f"  {fixes['measure']}\n")
        if trade := next((r["trade"] for r in fixes["rows"] if r["trade"]), ""):
            print(f"  Sharing: {trade}")
        if fixes.get("memory"):
            print(f"  Sharing: {fixes['memory']['words']}")
        for r in fixes["rows"]:
            if r.get("pays"):
                print(f"  {r['name']}: {r['pays']}")
        print("\n".join(f"  {x}" for x in fixes["assumed"]))
    if one := view["one_job"]:
        print("\nWhat one job cost everyone else")
        print("\n".join(f"  {x}" for x in (one["line"], one["later"], *one["notes"]) if x))
    print("\nWhat could not be checked")
    print("\n".join(f"  {x}" for x in why["cannot"] + ([] if held["known"] else [held["words"]])) or "  Nothing to add.")
    print("\nPeople may submit more once waits fall, so real gains are probably smaller. Use -o report.html for the full report.")


def run(args) -> None:
    session = _simulate(args)
    s = session.study.scenario
    print(json.dumps({"version": __version__, "seed": s.seed, "input_hash": s.input_hash, **json.loads(session.view())}, indent=1))


def report(args) -> None:
    out = _output(args.output)
    session = _simulate(args)
    _write(out, session.report(_form(out), json.dumps(session.first_fix())))


def _numbers(text: str) -> list[float]:
    """One number, or two with a comma between."""
    got = [float(x) for x in text.split(",")]
    if len(got) > 2:
        raise ValueError
    return got


def _output(path: str) -> Path:
    if Path(path).suffix.lower() not in (".html", ".htm", ".md", ".json", ".csv"):
        raise Problem("The report file must end in .html, .md, .json or .csv")
    return Path(path)


def _form(out: Path) -> str:
    return {".md": "md", ".json": "json", ".csv": "csv"}.get(out.suffix.lower(), "html")


def _write(out: Path, text: str) -> None:
    try:
        out.write_text(text, encoding="utf-8")
    except OSError as error:
        raise Problem(f"Cannot write {out}: {error.strerror}") from None
    print(f"wrote {out}")


def _which(p: argparse.ArgumentParser) -> None:
    """Which jobs of the log belong to the pool, and how to read its columns."""
    p.add_argument("--partition", help="Slurm partition that matches the pool")
    p.add_argument("--gpu-type", metavar="TYPE", help=f"GPU type that matches the pool, or {ALL} to combine them")
    p.add_argument("--no-slices", action="store_true", help="leave out jobs that used a slice of a GPU")
    p.add_argument("--column", action="append", metavar="NAME=COLUMN",
                   help="what a CSV calls one of these columns, such as submit=queued_since. Can be repeated")


def main(argv: list[str] | None = None) -> int:
    try:
        try:
            return _main(argv)
        finally:
            sys.stdout.flush()
    except BrokenPipeError:     # the reader left early, as head does
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())      # so Python's own last flush is quiet too
        return 141              # what a shell reports for any program stopped this way


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(prog="gpuggs", description=
                                     "Compare buying, renting, rescheduling and optimizing GPUs for one shared pool.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="command")
    c = commands.add_parser("check", help="quality report and reliability grade for a job log")
    c.add_argument("log", help="CSV or sacct export")
    c.add_argument("--gpus", type=int, help="GPUs in the pool. Leave it out to see a first guess")
    c.add_argument("--policy", choices=list(POLICIES), default="easy", help="how the pool is scheduled (default: easy)")
    _which(c)
    c.set_defaults(go=check)
    d = commands.add_parser("diagnose", help="why jobs waited, and which fix would shorten the queue most",
                            formatter_class=argparse.RawDescriptionHelpFormatter,
                            epilog=f"To export a Slurm log, with your own dates:\n\n  {SACCT_JOBSTATS} > jobs.txt\n\n"
                                   "Leave out AdminComment if your site does not use Jobstats.")
    d.add_argument("log", help="CSV or sacct export with start times")
    d.add_argument("--gpus", type=int, help="GPUs in the pool now. Leave it out to see a first guess")
    d.add_argument("--before", action="append", metavar="DATE=GPUS",
                   help="pool size before a date, such as 2026-05-10=56. Can be repeated")
    d.add_argument("--policy", choices=["easy", "fcfs"], default="easy", help="easy is backfill, fcfs is strict order (default: easy)")
    _which(d)
    d.add_argument("--won-back", type=_numbers, metavar="LOW,HIGH",
                   help="GPU time idle jobs hold, when the log has no GPU use. One number or two "
                        "(default: 0.01,0.06, which are guesses)")
    d.add_argument("--share", type=_numbers, metavar="LOW,HIGH",
                   help="one-GPU jobs that would share a GPU. One number or two (default: 0.5 when the log has GPU use, "
                        "else 0.1,0.75, which are guesses)")
    d.add_argument("--slower", type=float, metavar="TIMES",
                   help="how much longer a job runs when it shares. Only this number is then used (default: 1.2, and a range from "
                        "1.2 to 1.7 beside it, which are guesses)")
    d.add_argument("--gpu-memory", type=float, metavar="GB",
                   help="memory of one GPU, to check that two jobs fit (default: from the log, or 80)")
    d.add_argument("--memory-fill", type=float, default=.9, metavar="SHARE",
                   help="part of it that two jobs may use together, at their peaks (default: 0.9)")
    d.add_argument("--patience", type=float, default=24, metavar="HOURS",
                   help="with smallest jobs first, how long a job waits before it goes ahead (default: 24)")
    d.add_argument("--enough", type=float, default=ENOUGH, metavar="SHARE",
                   help="a fix with no new hardware leads at this share of the biggest drop (default: 0.9)")
    d.add_argument("--wage", type=float, metavar="DOLLARS", help=f"an hour of staff time (default: {WAGE})")
    d.add_argument("--hours", action="append", metavar="FIX=SETUP,MONTHLY",
                   help=f"staff hours for {', '.join(HOURS)}, such as idle=24,8. The defaults are guesses. Can be repeated")
    d.add_argument("--gpu-price", type=float, metavar="DOLLARS",
                   help=f"price of one GPU (default: {OWNERSHIP['price']:,}, an example)")
    d.add_argument("-o", "--output", metavar="FILE", help="save as .html, .md, .json or .csv")
    d.add_argument("--save-forecast", metavar="FILE",
                   help="save what this predicts as a small .json file. Do it before you change anything, so you can compare it later")
    d.set_defaults(go=diagnose)
    for name, go, words in (("run", run, "simulate a scenario and print results as JSON"),
                            ("report", report, "write the results as HTML, Markdown, JSON or CSV")):
        p = commands.add_parser(name, help=words)
        p.add_argument("scenario", help="scenario JSON, as saved by the app")
        p.add_argument("--jobs", metavar="FILE", help="job log for a scenario with an imported workload")
        if name == "report":
            p.add_argument("-o", "--output", required=True, metavar="FILE", help="a file ending in .html, .md, .json or .csv")
        p.set_defaults(go=go)
    args = parser.parse_args(argv)
    try:
        args.go(args)
    except Problem as problem:
        print(f"gpuggs: {problem}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
