"""Command line. The only module that touches files."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .bridge import Session
from .engine import POLICIES
from .importer import ImportProblem, prepare, read_log
from .reliability import grade


class Problem(Exception):
    pass


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise Problem(f"Cannot read {path}: {error.strerror}") from None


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
        ready = prepare(read_log(_read(args.log)), args.gpus, args.partition)
    except ImportProblem as problem:
        raise Problem(f"{args.log}: {problem}") from None
    q, g = ready.quality, grade(ready, args.gpus, args.policy)
    print(f"{q['rows_kept']:,} of {q['rows_read']:,} rows used, {q['first']} to {q['last']}, {q['full_weeks']} full weeks")
    print(f"GPU-hours: {q['gpu_hours_kept']:,.0f} used, {q['gpu_hours_dropped_share']:.1%} dropped")
    for reason, n in q["dropped"].items():
        print(f"  dropped, {reason}: {n:,}")
    if q["peak_gpus"]:
        print(f"Most GPUs in use at once: {q['peak_gpus']} (pool set to {args.gpus})")
    for warning in q["warnings"]:
        print(f"Note: {warning}")
    print(f"\n{g['label']}. {g['reason']}")
    for i, w in enumerate(g["windows"], 1):
        print(f"  window {i}: {w['jobs']:,} jobs, recorded {w['recorded_h']:.2f} h, simulated {w['simulated_h']:.2f} h, "
              f"off by {w['factor']:.2f}x")
    print(g["note"])


def run(args) -> None:
    session = _simulate(args)
    s = session.study.scenario
    print(json.dumps({"version": __version__, "seed": s.seed, "input_hash": s.input_hash, **json.loads(session.view())}, indent=1))


def report(args) -> None:
    out = Path(args.output)
    if out.suffix.lower() not in (".html", ".htm", ".md"):
        raise Problem("The report file must end in .html or .md")
    text = _simulate(args).report("md" if out.suffix.lower() == ".md" else "html")
    try:
        out.write_text(text, encoding="utf-8")
    except OSError as error:
        raise Problem(f"Cannot write {out}: {error.strerror}") from None
    print(f"wrote {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gpuggs", description=
                                     "Compare buying, renting, rescheduling and optimizing GPUs for one shared pool.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="command")
    c = commands.add_parser("check", help="quality report and reliability grade for a job log")
    c.add_argument("log", help="CSV or sacct export")
    c.add_argument("--gpus", type=int, required=True, help="GPUs in the pool")
    c.add_argument("--policy", choices=list(POLICIES), default="easy", help="how the pool is scheduled (default: easy)")
    c.add_argument("--partition", help="Slurm partition that matches the pool")
    c.set_defaults(go=check)
    for name, go, words in (("run", run, "simulate a scenario and print results as JSON"),
                            ("report", report, "write an HTML or Markdown report")):
        p = commands.add_parser(name, help=words)
        p.add_argument("scenario", help="scenario JSON, as saved by the app")
        p.add_argument("--jobs", metavar="FILE", help="job log for a scenario with an imported workload")
        if name == "report":
            p.add_argument("-o", "--output", required=True, metavar="FILE", help="report.html or report.md")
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
