"""The diagnosis from log text to words, on small logs where the answer is known."""
import json
from pathlib import Path

import pytest
from logs import csv_text, history

from gpuggs.bridge import Session, text_hash
from gpuggs.cli import main
from gpuggs.diagnose import PARTS, SHARING, change, reach, read_ask, start
from gpuggs.importer import ImportProblem, read_log

T = 1_767_225_600       # 2026-01-01


def log(*rows, more=""):
    """Rows of submit, start and runtime in hours, GPUs, and any more columns. A first job ends at once, so all others count."""
    lines = [f"{T},{T},1,1{',' * more.count(',')}"]
    lines += [f"{T + a * 3600:.0f},{T + b * 3600:.0f},{c * 3600:.0f},{','.join(map(str, rest))}" for a, b, c, *rest in rows]
    return f"submit,start,runtime_s,gpus{more}\n" + "\n".join(lines) + "\n"


def ask(text, gpus=4, **more):
    s = Session()
    assert json.loads(s.read_log(text))["error"] is None
    first = json.loads(s.diagnose(json.dumps({"gpus": gpus, **more})))
    if first["error"]:
        return first
    while s.diagnose_step():
        pass
    return json.loads(s.diagnosed()) | {"session": s, "first": first}


def saved(v, name, form):
    """The report from the view alone, the way the app keeps it."""
    view = {k: x for k, x in v.items() if k not in ("session", "first")}
    return Session().why_report(json.dumps({"view": view, "name": name, "form": form}))


def simulated(policy="easy", **more):
    jobs, starts = history(days=60, policy=policy, load=.8)
    return ask(csv_text(jobs, starts), 8, policy=policy, **more)


def test_the_split_in_words():
    """A holds 3 of 4 for 9 hours. B wants 2 and waits those 9 hours short, then 1 more with enough free."""
    v = ask(log((1, 1, 9, 3), (1, 11, 1, 2)))
    assert v["why"]["answer"] == (
        "For 90% of the waiting, too few GPUs were free. For the other 10%, enough were free in total, but the order, priorities, "
        "limits or free GPUs spread across machines may have held jobs back.")
    assert (v["why"]["waited_h"], v["why"]["free_h"], v["why"]["delayed"]) == (10, 1, 1)
    assert v["first"]["why"] == v["why"] and v["first"]["fixes"] is None        # the split needs no replay


def test_only_shortage_only_free_and_no_waiting():
    assert ask(log((1, 1, 9, 4), (1, 10, 1, 2)))["why"]["answer"] == "For all of the waiting, too few GPUs were free."
    free = ask(log((1, 1, 9, 1), (1, 10, 1, 2)))["why"]
    assert free["answer"].startswith("For none of the waiting") and "Buying may not fix this" in free["next"]
    assert "Use backfill first" in ask(log((1, 1, 9, 1), (1, 10, 1, 2)), policy="fcfs")["why"]["next"]
    calm = ask(log((1, 1, 9, 1), (1, 1, 1, 2)))["why"]
    assert calm["answer"] == "No job waited more than a minute." and calm["next"].startswith("Hardly anyone waits")


def test_the_wrong_pool_size_stops_and_says_when():
    text = log((1, 1, 5, 4), (30, 30, 5, 4), (31, 31, 1, 2))
    assert "On 2026-01-02 the log shows 6 GPUs in use, but the pool is set to 4" in ask(text)["error"]
    assert ask(text, 6)["error"] is None
    assert ask(text, 6, before=[["2026-01-02", 4]])["error"] is None
    assert "On 2026-01-01" in ask(text, 6, before=[["2026-01-02", 3]])["error"]


def test_a_replay_that_is_far_off_shows_no_savings():
    """Everyone waited 9 hours beside free GPUs, which no replay repeats."""
    v = ask(log(*((i, i + 9, 1, 1) for i in range(1, 41))))
    assert not v["match"]["ok"] and v["fixes"] is None and v["finished"] and "no savings are shown" in v["match"]["words"]
    assert v["why"]["waited_h"] == 360
    assert "No savings are shown" in saved(v, "x", "html")


def test_a_replay_of_the_same_rules_matches_and_ranks():
    v = simulated()
    assert v["match"]["ok"] and v["match"]["rows"][-1]["factor"] < 1.05 and v["finished"]
    cuts = [r["cut"] for r in v["fixes"]["rows"]]
    assert cuts == sorted(cuts, reverse=True) and {r["id"] for r in v["fixes"]["rows"]} == {
        "limits", "small", "small_known", "grow 0"}
    # The log has no GPU use, so these two rest on guesses and are not ranked.
    assert {r["id"] for r in v["fixes"]["could"]} == {"idle", "share"}
    idle = next(r for r in v["fixes"]["could"] if r["id"] == "idle")["ends"][-1]
    assert idle["draws"] == 10 and idle["low"] < idle["cut"] < idle["high"]
    assert "1% and 6% of the GPU time held by idle jobs are guesses" in v["fixes"]["assumed"][0]


def test_strict_order_is_offered_backfill():
    v = simulated("fcfs")
    assert any(r["id"] == "backfill" for r in v["fixes"]["rows"]) and v["fixes"]["left_out"][0]["name"] == "Better time limits"


def test_missing_use_is_never_zero():
    rows = [(1, 1, 9, 3), (1, 10, 1, 2)]
    assert ask(log(*rows))["why"]["held"] == {"known": False,
                                              "words": "This log has no GPU use, so held but idle GPUs could not be checked."}
    held = ask(log((*rows[0], 0), (*rows[1], 90), more=",gpu_util"))["why"]["held"]
    assert held["gpu_hours"] == 27 and held["share"] == pytest.approx(27 / 29, abs=1e-3) and "part of the shortage" in held["words"]
    some = ask(log((*rows[0], ""), (*rows[1], 90), more=",gpu_util"))["why"]["held"]
    assert some["gpu_hours"] == 0 and "covers 7% of the GPU-hours" in some["words"]


def test_a_log_without_start_times_says_so():
    s = Session()
    s.read_log("submit,runtime_s,gpus\n0,100,1\n")
    assert "no start times" in json.loads(s.diagnose('{"gpus": 4}'))["error"]
    assert "Import a job log" in json.loads(Session().diagnose('{"gpus": 4}'))["error"]


@pytest.mark.parametrize("bad", [
    {}, {"gpus": 0}, {"gpus": 2.5}, {"gpus": True}, {"gpus": 4, "policy": "x"}, {"gpus": 4, "won_back": 2}, {"gpus": 4, "slower": .5},
    {"gpus": 4, "share": "1"}, {"gpus": 4, "before": [["soon", 4]]}, {"gpus": 4, "before": [["2026-01-01", 0]]},
    {"gpus": 4, "before": [["2026-01-01", 2], ["2026-01-01", 3]]}])
def test_bad_settings_are_refused(bad):
    with pytest.raises(ImportProblem):
        read_ask(bad)


def test_reports_hold_the_same_answer_and_escape_names():
    v = simulated()
    page, text = saved(v, "<b>lab</b>", "html"), saved(v, "lab", "md")
    assert "<b>lab" not in page and "&lt;b&gt;lab" in page and 'class="bars"' in page
    for words in (v["why"]["answer"], v["fixes"]["answer"], v["match"]["words"]):
        assert words in page and words in text
    assert page.index("How well this matches") < page.index("Why jobs waited") < page.index("Which fix would help most")
    assert "Slurm priorities, fairshare and limits are not modeled." in page


def test_changes_in_words():
    row = lambda cut, ceiling=False: {"cut": cut, "ceiling": ceiling}
    assert [change(row(.16)), change(row(.07, True)), change(row(-.13, True)), change(row(.001))] == \
        ["16% less", "at most 7% less", "13% more", "no change"]
    assert [top for top, _ in PARTS] == sorted(top for top, _ in PARTS)


def test_the_sharing_caution_matches_the_study():
    study = json.loads((Path(__file__).parents[1] / "studies/which_fix/results/summary.json").read_text())
    bands = study["sharing"]["share_75%_1.2x"]["bands"]
    assert [(b["one_gpu_share"][1], b["windows"], abs(round(b["typical"] * 100)), b["worse"]) for b in bands] == list(SHARING)


def test_command_line(tmp_path, capsys):
    jobs, starts = history(days=60, load=.8)
    path, page = tmp_path / "jobs.csv", tmp_path / "report.html"
    path.write_text(csv_text(jobs, starts))
    assert main(["diagnose", str(path), "--gpus", "8"]) == 0
    text = capsys.readouterr().out
    assert all(x in text for x in ("too few GPUs were free", "Which fix would help most", "Stop idle jobs",
                                  "What could not be checked"))
    assert main(["diagnose", str(path), "--gpus", "8", "-o", str(page)]) == 0
    assert "Which fix would help most" in page.read_text()
    for wrong, words in ((["--gpus", "4"], "Enter the right size"), (["--gpus", "8", "--before", "May"], "DATE=GPUS"),
                         (["--gpus", "8", "-o", "x.pdf"], "must end in"),
                         (["--gpus", "8", "--before", "2026-02-01=7"], "Enter the right size")):
        assert main(["diagnose", str(path), *wrong]) == 2 and words in capsys.readouterr().err


@pytest.mark.parametrize("name", ["example-line", "example-full", "example-idle"])
def test_the_shipped_diagnoses_are_current(name):
    """If this fails, run python web/scripts/precompute.py --words"""
    folder = Path(__file__).parents[1] / "web/src/generated/examples"
    data, text = json.loads((folder / f"{name}.json").read_text()), (folder / f"{name}.csv").read_text()
    d, first = start(read_log(text), json.dumps(data["scenario"]["pool"]))
    assert d is not None, first
    for _ in d.steps():
        pass
    assert json.loads(json.dumps(d.view())) == data["diagnosis"] and text_hash(text) == data["hash"]


def test_sharing_says_whether_memory_was_checked():
    """Six one-GPU jobs of two hours on two GPUs. With peaks, 30 and 40 GB fit together and 75 GB never does."""
    rows = [(1, 1 + 2 * (i // 2), 2, 1) for i in range(6)]
    plain = log(*rows)
    v = ask(plain, 2)
    words = "Memory was not checked, so this may be too optimistic."
    assert v["fixes"]["memory"]["words"] == words and words in saved(v, "x", "md") and "memory limits" in v["limits"][-1]
    head, *lines = plain.strip().split("\n")
    peaks = "\n".join([head + ",gpu_mem_gb", *(f"{x},{p}" for x, p in zip(lines, (75, 30, 40, 75, 75, 30, "")))]) + "\n"
    v = ask(peaks, 2, share=1)
    m = v["fixes"]["memory"]
    assert (m["checked"], m["could"], m["ones"], m["from"]) == (True, 3, 6, "guess") and "72 GB" in m["words"]
    assert "1 have no memory data" in m["words"] and words not in saved(v, "x", "md") and "peak memory" in v["limits"][-1]
    v = ask(peaks, 2, share=1, gpu_gb=200)
    assert v["fixes"]["memory"]["could"] == 5 and v["settings"]["gpu_gb"] == 200
    assert "gpu_gb must be" in ask(peaks, 2, gpu_gb=0)["error"] and "fill must be" in ask(peaks, 2, fill=2)["error"]


# Sharing at every slowdown, docs/spec.md section 13

def test_the_slowdown_range_leaves_the_ranking_alone():
    """The same draws at 1.2x, 1.5x and 1.7x. Everything ranked is what 1.2 alone gives."""
    default, typed = simulated(), simulated(slower=1.2)
    plain = lambda v: [{k: x for k, x in r.items() if k not in ("slowed", "range")} for r in v["fixes"]["rows"]]
    assert plain(default) == plain(typed) and default["fixes"]["answer"] == typed["fixes"]["answer"]
    assert default["settings"]["slowdowns"] == [1.5, 1.7] and typed["settings"]["slowdowns"] == []
    ends = lambda v: next(r for r in v["fixes"]["could"] if r["id"] == "share")["ends"]
    for a, b in zip(ends(default), ends(typed), strict=True):
        assert [x["slower"] for x in a["slowed"]] == [1.2, 1.5, 1.7] and [x["slower"] for x in b["slowed"]] == [1.2]
        assert a["total_h"] == b["total_h"] == a["slowed"][0]["total_h"] and a["range"] and not b["range"]
    for x in (1.5, 1.7):        # the same as typing that number, so only the slowdown differs
        alone = ends(simulated(slower=x))
        assert [e["total_h"] for e in alone] == [next(y["total_h"] for y in e["slowed"] if y["slower"] == x) for e in ends(default)]


def test_the_extra_replays_come_after_the_ranking():
    jobs, starts = history(days=60, load=.8)
    s = Session()
    s.read_log(csv_text(jobs, starts))
    s.diagnose('{"gpus": 8}')
    d = s._diagnosis
    while not d.ranked:
        s.diagnose_step()
    assert not any("@" in key for key, _, _ in d.fixes.got) and not d.jobs.got
    v = json.loads(s.diagnosed())
    assert v["ranked"] and not v["finished"] and not any(e["range"] for r in v["fixes"]["could"] for e in r["ends"] if "range" in e)
    for _ in d.fixes.slowed:
        s.diagnose_step()
    assert d.fixes.all_slowed and not d.jobs.got


@pytest.mark.parametrize("totals, words", [
    ([21534, 9000, 4627], "4,627 to 21,534 h sooner"), ([106, -179, -463], "463 h later to 106 h sooner"),
    ([-106, -463], "106 to 463 h later"), ([0, -463], "0 to 463 h later"), ([106], ""), ([.2, -.3], "")])
def test_the_range_says_when_the_low_end_is_later(totals, words):
    assert reach(totals) == (words and f"{words}, depending on how much sharing slows jobs")


def test_the_range_is_beside_sharing_everywhere(tmp_path, capsys):
    jobs, starts = history(days=60, load=.8)
    path = tmp_path / "jobs.csv"
    path.write_text(csv_text(jobs, starts))
    assert main(["diagnose", str(path), "--gpus", "8"]) == 0
    assert capsys.readouterr().out.count("depending on how much sharing slows jobs") == 2       # the low and the high share
    assert main(["diagnose", str(path), "--gpus", "8", "--slower", "1.2"]) == 0
    assert "depending on" not in capsys.readouterr().out
    v = simulated()
    assert saved(v, "x", "md").count("depending on how much sharing slows jobs") == 2
