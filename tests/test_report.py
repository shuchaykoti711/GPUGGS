import json
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
from logs import csv_text, history

from gpuggs import __version__
from gpuggs.bridge import Session
from gpuggs.cli import main
from gpuggs.scenario import DEFAULT

NASTY = '<script>alert(1)</script> | *x* [a](http://b)'


def raw(**changes):
    return json.loads(json.dumps(DEFAULT)) | {"replicates": 2, "demand": DEFAULT["demand"][1:4]} | changes


def session(data, log=None):
    s = Session()
    if log:
        assert json.loads(s.read_log(log))["error"] is None
    assert json.loads(s.set_scenario(json.dumps(data)))["error"] is None
    s.begin(2)
    while s.step():
        pass
    return s


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.links = [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.links += [v for k, v in attrs if k in ("src", "href")]


@pytest.fixture(scope="module")
def example():
    s = session(raw())
    return s, json.loads(s.view()), s.report("html"), s.report("md")


def test_both_formats_have_everything(example):
    s, view, html, md = example
    k = view["v_grid"].index(1)
    for text in (html, md):
        for part in (view["answer"][k].replace("'", "&#x27;") if text is html else view["answer"][k],
                     "becomes worthwhile, by future demand",
                     "2026-12-28", "Runpod on-demand price", "exploration only", "Safest option", "What would change the answer",
                     "If prices change", "Rough estimate, not a quote", "Out of stock",
                     "Limits", __version__, "Seed", s.study.scenario.input_hash, "Rent after 24 h",
                     "Demand exceeds capacity, the queue keeps growing"):
            assert part in text, part


def test_a_speedup_is_named_as_an_assumption(example):
    s, view, html, md = example
    k = view["v_grid"].index(1)
    note = view["faster"][k]
    assert view["speedup"][k] is None and note.startswith("If you can make jobs 1.2x faster, ") and "measured" in note
    for text in (html, md):
        assert text.index(note) < text.index("Reliability") and "Optimize code 1.2x (if you can make jobs 1.2x faster)" in text
    fast = json.loads(json.dumps(DEFAULT["options"]))
    fast[-1]["measured"] = [[12, 10]]
    done = session(raw(options=fast))
    note = json.loads(done.view())["speedup"][k]
    assert note["if"].startswith("Only if every job gains what the one you measured did: 1.2x.")
    assert note["if"] in done.report("md") and note["without"].split(",")[0] in done.report("md")


def test_html_is_self_contained(example):
    tags = Tags(example[2])
    assert example[2].startswith("<!doctype html>") and "script" not in tags.tags and not tags.links
    assert tags.tags.count("table") >= 4


def test_text_from_files_is_escaped():
    demand = [{"name": NASTY, "multiplier": 1}]
    s = session(raw(name=NASTY, demand=demand, prices_as_of=NASTY))
    html, md = s.report("html"), s.report("md")
    assert "script" not in Tags(html).tags and "&lt;script&gt;" in html
    assert "<script>" not in md and "[a](" not in md
    tables = [line for line in md.splitlines() if line.startswith("|")]
    # An unescaped bar would add a column. The input table has 4 bars per row, results 11,
    # break-even prices 5, and prices and reproduce 3.
    assert {line.replace("\\|", "").count("|") for line in tables} == {3, 4, 5, 11}


def test_no_dollar_advice_without_support():
    log = csv_text(*history(days=60), columns=("submit", "runtime_s", "gpus"))
    md = session(raw(workload={"kind": "import"}), log).report("md")
    assert "Not supported" in md and "does not support dollar advice" in md
    assert "Net benefit" not in md and "Safest option" not in md and "Mean wait" in md


def files(tmp_path, data=None, log=None):
    scenario, jobs = tmp_path / "scenario.json", tmp_path / "jobs.csv"
    scenario.write_text(json.dumps(data or raw()))
    jobs.write_text(log or csv_text(*history()))
    return str(scenario), str(jobs)


def test_cli_check(tmp_path, capsys):
    _, jobs = files(tmp_path)
    assert main(["check", jobs, "--gpus", "8"]) == 0
    out = capsys.readouterr().out
    assert "Supported by past queues" in out and "does not prove a purchase will help" in out and "rows used" in out


def test_cli_run_matches_the_session(tmp_path, capsys, example):
    scenario, _ = files(tmp_path)
    assert main(["run", scenario]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["scenarios"] == example[1]["scenarios"] and got["input_hash"] and got["version"] == __version__


def test_cli_report_writes_the_format_of_the_file_name(tmp_path, capsys):
    scenario, jobs = files(tmp_path, raw(workload={"kind": "import"}))
    html, md = tmp_path / "r.html", tmp_path / "r.md"
    assert main(["report", scenario, "--jobs", jobs, "-o", str(html)]) == 0
    assert main(["report", scenario, "--jobs", jobs, "-o", str(md)]) == 0
    assert html.read_text().startswith("<!doctype html>") and md.read_text().startswith("# ")


@pytest.mark.parametrize("args,words", [
    (["check", "missing.csv", "--gpus", "8"], "missing.csv"), (["check", "{jobs}", "--gpus", "1"], "GPU-hours"),
    (["run", "missing.json"], "missing.json"), (["run", "{imported}"], "--jobs"), (["run", "{bad}"], "pool.gpus")])
def test_cli_errors_are_one_clear_line(tmp_path, capsys, args, words):
    _, jobs = files(tmp_path)
    imported, bad = tmp_path / "i.json", tmp_path / "b.json"
    imported.write_text(json.dumps(raw(workload={"kind": "import"})))
    bad.write_text(json.dumps(raw(pool={"gpus": -1, "policy": "easy"})))
    assert main([a.format(jobs=jobs, imported=imported, bad=bad) for a in args]) == 2
    err = capsys.readouterr().err.strip()
    assert words in err and "Traceback" not in err and len(err.splitlines()) == 1


def test_a_report_from_a_log_shows_real_beside_replayed_waits(example):
    log = (Path(__file__).parents[1] / "web/public/sample-jobs.csv").read_text()
    s = session(raw(workload={"kind": "import"}), log)
    rows, page = json.loads(s.view())["reliability"]["by_size"], s.report("html")
    assert [r["who"] for r in rows] == ["One-GPU jobs", "Multi-GPU jobs", "All jobs"]
    assert rows[2]["jobs"] == rows[0]["jobs"] + rows[1]["jobs"] and rows[2]["factor"] < 1.05
    assert page.index("How well this matches your cluster") < page.index("not modeled") < page.index("<h2>Inputs")
    assert "How well this matches" not in example[2]


def test_a_report_leads_with_the_same_fix_as_the_diagnosis(tmp_path, capsys):
    shipped = Path(__file__).parents[1] / "web/src/generated/examples"
    kept = json.loads((shipped / "example-idle.json").read_text())
    lead = kept["diagnosis"]["fixes"]["costs"]["lead"]
    s = session(kept["scenario"], (shipped / "example-idle.csv").read_text())
    assert s.first_fix()["do"] == lead["do"]
    md = s.report("md", json.dumps(lead))
    assert md.index(lead["do"]) < md.index("Of buying, renting and scheduling: ")
    assert json.loads(s.report("json", json.dumps(lead)))["result"]["first"]["do"] == lead["do"]
    assert "Of buying, renting and scheduling" not in s.report("md")      # nothing comes first
    line = json.loads((shipped / "example-line.json").read_text())
    s = session(line["scenario"], (shipped / "example-line.csv").read_text())
    assert s.report("md", json.dumps(line["diagnosis"]["fixes"]["costs"]["lead"])) == s.report("md")     # both say backfill


def test_both_answers_say_why_they_name_different_numbers_of_gpus(capsys):
    shipped = Path(__file__).parents[1] / "web/src/generated/examples"
    page = json.loads((shipped / "example-full.json").read_text())
    s = session(page["scenario"], (shipped / "example-full.csv").read_text())
    md = s.report("md")
    assert "Buy 8 more GPUs" in md and "This weighs dollars and tried buying 2, 4 and 8 more." in md
    assert main(["diagnose", str(shipped / "example-full.csv"), "--gpus", "32"]) == 0
    top = capsys.readouterr().out.split("\n\n")[0]
    assert "3 more GPUs would help most of the fixes tried here, and no larger number was tried." in top
    assert "This replay does not say how many GPUs to buy." in top and "not dollars, and tried at most 3 more GPUs" in top


@pytest.mark.parametrize("args", [["diagnose", "{log}", "--gpus", "32"], ["diagnose", "--help"]])
def test_a_reader_that_leaves_early_is_no_error(args):
    log = Path(__file__).parent / "logs/clean.txt"
    run = subprocess.Popen([sys.executable, "-m", "gpuggs.cli", *(a.format(log=log) for a in args)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    run.stdout.close()          # what head does, but always before the first line
    assert run.stderr.read() == "" and run.wait() == 141
    run.stderr.close()
