"""The saved forecast, docs/spec.md section 13. It has to hold no names, and be the same from the page and the command line."""
import json
import re
from pathlib import Path

import pytest
from test_messy import EXAMPLES, LOGS, run, said

from gpuggs.bridge import Session
from gpuggs.fixcost import cost

SRC = Path(__file__).parents[1] / "src/gpuggs"
DAY = "2020-02-03"


def browser(x):
    """What a trip through the page does to a number: 24.0 comes back as 24."""
    if isinstance(x, dict):
        return {k: browser(v) for k, v in x.items()}
    if isinstance(x, list):
        return [browser(v) for v in x]
    return int(x) if isinstance(x, float) and x.is_integer() else x


def page(v, **prices):
    """The file as the web app saves it, and the reason when there is none."""
    s = Session()
    v = browser(v)
    if prices:
        got = json.loads(s.why_costs(json.dumps({"rows": v["fixes"]["rows"] + v["fixes"]["could"], "prices": prices, "tried": True})))
        v["fixes"]["costs"] = browser(got["costs"])
    got = json.loads(s.why_forecast(json.dumps({"view": v, "date": DAY})))
    return got["error"] or got["text"]


def undated(text):
    assert len(re.findall(r'"date": "\d{4}-\d\d-\d\d"', text)) == 1
    return re.sub(r'"date": "[\d-]+"', "", text)


@pytest.mark.parametrize("name, gpus, flags, prices, ask", [
    ("clean.txt", 32, [], {}, {}),
    ("clean.txt", 32, ["--slower", "1.2", "--before", "2026-01-20=32"], {}, {"slower": 1.2, "before": [["2026-01-20", 32]]}),
    ("example-idle.csv", 24, [], {}, {}),
    ("example-full.csv", 32, ["--enough", ".5", "--wage", "60"], {"enough": .5, "wage": 60}, {}),
])
def test_the_page_and_the_command_line_save_the_same_file(name, gpus, flags, prices, ask, tmp_path, capsys):
    log, file = LOGS / name if (LOGS / name).exists() else EXAMPLES / name, tmp_path / "f.json"
    code, out = said(capsys, "diagnose", log, "--gpus", gpus, *flags, "--save-forecast", file)
    assert code == 0 and "wrote" in out
    assert undated(file.read_text()) == undated(page(run(name, gpus, **ask), **prices))


def test_it_holds_what_was_predicted():
    v = run("clean.txt")
    f = json.loads(page(v))
    assert list(f) == ["what", "date", "version", "log", "settings", "guesses", "answer", "holds_up", "waits"]
    assert f["date"] == DAY and f["version"] == v["version"] and f["log"] == v["log"]
    assert f["guesses"] == {"slower": [1.2, 1.5, 1.7], "share": [.1, .75], "idle": [.01, .06], "run_times": "limits"}
    assert f["answer"]["words"] == v["fixes"]["answer"] and f["answer"]["fix"]["name"] == "2 more GPUs"     # the one the words name
    assert f["holds_up"] == v["fixes"]["costs"]["holds"] and f["holds_up"]["result"] == "changes"
    two = next(x for x in f["waits"]["with"] if x["name"] == "2 more GPUs")
    real = next(r for r in v["fixes"]["rows"] if r["name"] == "2 more GPUs")
    assert two["average_wait_h"] == pytest.approx(real["waited_h"] / f["waits"]["jobs"], abs=.001)
    assert f["waits"]["today_h"] == pytest.approx(v["fixes"]["now_h"] / f["waits"]["jobs"], abs=.001)
    assert sum(x["id"] == "share" for x in f["waits"]["with"]) == 6         # two shares at three slowdowns


def test_with_gpu_use_the_one_share_is_kept_and_idle_time_is_no_guess():
    f = json.loads(page(run("example-idle.csv", 24)))
    assert f["guesses"]["share"] == [.5] and f["guesses"]["idle"] == [] and f["holds_up"]["result"] == "holds up"


def test_no_names_and_no_jobs(tmp_path, capsys):
    """Every name in the log is marked, and so is the file."""
    head, *rows = (EXAMPLES / "example-line.csv").read_text().splitlines()
    at = head.split(",").index("user")
    marked = [f"{head},job_name,account"]
    for i, row in enumerate(rows):
        cells = row.split(",")
        cells[0], cells[at] = f"zzid{i}", f"zzuser{cells[at]}"
        marked.append(",".join([*cells, f"zzjob{i}", "zzlab"]))
    log, file = tmp_path / "zzfile.csv", tmp_path / "f.json"
    log.write_text("\n".join(marked) + "\n")
    code, _ = said(capsys, "diagnose", log, "--gpus", 16, "--policy", "fcfs", "--save-forecast", file)
    text = file.read_text()
    assert code == 0 and "zz" not in text and "user" not in text and len(text) < 8000
    assert not any(row.split(",")[1] in text for row in rows)              # no job's submit time either
    lengths = []
    json.loads(text, object_hook=lambda d: lengths.extend(len(x) for x in d.values() if isinstance(x, list)) or d)
    assert max(lengths) < 20                                                # no list as long as a log


def test_another_log_has_another_fingerprint():
    assert json.loads(page(run("clean.txt")))["log"] != json.loads(page(run("othercols.txt")))["log"]


def test_an_earlier_forecast_is_never_replaced_and_odd_names_are_refused(tmp_path, capsys):
    file = tmp_path / "f.json"
    file.write_text("mine")
    code, out = said(capsys, "diagnose", "clean.txt", "--gpus", 32, "--save-forecast", file)
    assert code == 2 and "already there" in out and file.read_text() == "mine"
    assert said(capsys, "diagnose", "clean.txt", "--gpus", 32, "--save-forecast", tmp_path / "f.html")[0] == 2


def test_nothing_is_saved_without_a_finished_comparison():
    v = run("clean.txt")
    v["fixes"]["tried"] = False
    assert page(v).startswith("There is no forecast to save")
    v["fixes"] = None
    assert page(v).startswith("There is no forecast to save")
    got = json.loads(Session().why_forecast(json.dumps({"view": v, "date": "today"})))
    assert "is not a date" in got["error"]


def test_only_the_command_line_reads_the_clock():
    clock = re.compile(r"\.today\(|\.now\(|utcnow|time\.time\(|^import time|from time import", re.M)
    assert [p.name for p in sorted(SRC.glob("*.py")) if clock.search(p.read_text())] == ["cli.py"]


def test_costs_name_the_fix_that_the_words_name():
    v = run("clean.txt")
    assert cost(v["fixes"]["rows"] + v["fixes"]["could"], None, True)["named"]["name"] in v["fixes"]["answer"]
