import json
from pathlib import Path

import pytest

from gpuggs.ipw import SummaryProblem, read_summaries, read_summary
from gpuggs.modelchoice import EXAMPLE, analyze

FILES = Path(__file__).parent / "ipw"


def text(name):
    return (FILES / f"{name}.json").read_text()


def edited(name, **totals):
    data = json.loads(text(name))
    data["totals"] |= totals
    return json.dumps(data)


def said(got, words):
    return any(words in note for note in got["notes"])


def test_a_run_imports_without_grading_energy():
    got = read_summary(text("run"))
    # 30 kJ of GPU and 3 kJ of CPU energy per task. Grading used 5 kJ more on each, which does not count.
    assert got["row"] == {"name": "small-model", "machine": "", "success": .65, "cost": .05, "energy_kj": 33, "seconds": 240,
                          "tested": 120}
    assert (got["dataset"], got["queries"]) == ("gaia", 120)
    assert got["notes"] == []
    assert "leaves out memory" in read_summaries([{"name": "run", "text": text("run")}])["warnings"][0]


def test_a_bench_run_imports_and_leaves_time_blank():
    got = read_summary(text("bench"))
    assert got["row"]["energy_kj"] == 40 and got["row"]["seconds"] is None
    assert said(got, "does not say whether tasks overlapped")


def test_timeouts_count_as_failures_and_both_rates_are_shown():
    got = read_summary(text("run-timeouts"))
    assert got["row"]["success"] == .6
    assert said(got, "Success rate is 60.0%. IPW reports 75.0%") and said(got, "Only 40 tasks")


@pytest.mark.parametrize("totals", [{"gpu_energy_joules": 0.0, "cpu_energy_joules": 0.0}, {"gpu_energy_joules": 0},
                                    {"cpu_energy_joules": 0.0}])
def test_a_reading_of_zero_joules_is_a_failed_meter(totals):
    got = read_summary(edited("run", **totals))
    assert got["row"]["energy_kj"] is None and said(got, "a meter failed")


def test_one_task_with_zero_joules_spoils_the_total():
    data = json.loads(text("run"))
    data["statistics"]["cpu_energy_joules"]["min"] = 0.0
    assert read_summary(json.dumps(data))["row"]["energy_kj"] is None


@pytest.mark.parametrize("key, field, words", [("gpu_energy_joules", "energy_kj", "Energy is missing"),
                                               ("cpu_energy_joules", "energy_kj", "CPU energy is missing"),
                                               ("cost_usd", "cost", "Cost is missing"),
                                               ("wall_clock_s", "seconds", "Machine time is missing")])
@pytest.mark.parametrize("how", ["null", "absent"])
def test_missing_is_blank_with_a_reason_and_never_zero(key, field, words, how):
    data = json.loads(text("run"))
    data["totals"][key] = None
    if how == "absent":
        del data["totals"][key]
    got = read_summary(json.dumps(data))
    assert got["row"][field] is None and said(got, words)


def test_zero_cost_and_zero_time_are_left_for_the_person():
    free = read_summary(edited("run", cost_usd=0.0))
    assert free["row"]["cost"] is None and said(free, "Enter 0 if it was free")
    instant = read_summary(edited("run", wall_clock_s=0))
    assert instant["row"]["seconds"] is None and said(instant, "Machine time is missing")


def test_overlapping_tasks_leave_time_and_energy_blank():
    got = read_summary(text("run-overlapping"))
    assert got["row"]["seconds"] is None and got["row"]["energy_kj"] is None
    assert said(got, "Machine time is blank because 8 tasks ran at once") and said(got, "Energy is blank because 8 tasks ran at once")


def test_energy_is_blank_when_overlap_is_unknown_and_the_run_was_not_metered():
    data = json.loads(text("bench"))
    del data["bench_telemetry"]
    got = read_summary(json.dumps(data))
    assert got["row"]["energy_kj"] is None and said(got, "Energy is blank because the file does not say")


def test_overlapping_energy_gives_no_energy_advice_until_it_is_entered():
    read = read_summaries([{"name": n, "text": text(n)} for n in ("run", "run-overlapping")])
    rows = [r["row"] | {"machine": "1x H100"} for r in read["models"]]
    ask = EXAMPLE | {"models": rows, "limits": {"tasks": 1000, "energy": 50}}
    got = analyze(ask)
    assert "energy" in got["off"] and got["map"]["cells"] is None and got["best"]["mj"] is None
    assert [x["limit"] for x in got["limits"]] == ["tasks"]
    rows[1]["energy_kj"] = 5
    assert "energy" not in analyze(ask)["off"]


def test_null_energy_and_cost_stay_missing():
    cloud = read_summary(text("run-cloud"))
    assert cloud["row"]["energy_kj"] is None and cloud["row"]["cost"] == .4 and said(cloud, "Energy is missing")
    gpu = read_summary(text("run-gpu-only"))
    assert gpu["row"]["energy_kj"] is None and said(gpu, "GPUs alone used 20 kJ per task")
    assert gpu["row"]["cost"] is None and said(gpu, "Cost is missing")


def test_totals_over_some_tasks_are_not_used():
    got = read_summary(text("run-partial"))
    assert got["row"]["energy_kj"] is None and got["row"]["cost"] is None
    assert said(got, "Energy was measured on 60 of 120 tasks") and said(got, "Cost was recorded on 60 of 120 tasks")


@pytest.mark.parametrize("content, words", [
    (text("profile"), "from ipw profile, which records no results"),
    (text("run")[:400], "not valid JSON"),
    ("", "not valid JSON"),
    ("[1]", "not a summary.json"),
    ("{}", "totals is missing"),
    (edited("run", resolved=None), "totals.resolved is missing"),
    (edited("run", queries=0), "no tasks"),
    (edited("run", resolved=500), "more tasks succeeded"),
    (edited("run", cost_usd="6"), "totals.cost_usd is not a usable number"),
    (edited("run", gpu_energy_joules=float("nan")), "totals.gpu_energy_joules is not a usable number"),
])
def test_unusable_files_say_why(content, words):
    with pytest.raises(SummaryProblem, match=words):
        read_summary(content)


def test_one_bad_file_does_not_stop_the_rest():
    got = read_summaries([{"name": n, "text": text(n)} for n in ("run", "profile", "run-timeouts")])
    assert [r["file"] for r in got["models"]] == ["run", "run-timeouts"]
    assert [p["file"] for p in got["problems"]] == ["profile"]
    assert "different datasets: gaia, hle" in got["warnings"][0] and "40, 120" in got["warnings"][1]
    assert read_summaries([{"name": n, "text": text(n)} for n in ("run-cloud", "run-gpu-only")])["warnings"] == []
    many = read_summaries([{"name": "run", "text": text("run")}] * 7)
    assert len(many["models"]) == 6 and "Only 6 models fit" in many["problems"][0]["message"]


def test_imported_rows_go_straight_into_the_solver():
    rows = [r["row"] for r in read_summaries([{"name": n, "text": text(n)} for n in ("run", "run-other")])["models"]]
    limits = {"tasks": 1000, "energy": 50, "hours": 100}
    got = analyze(EXAMPLE | {"models": [r | {"machine": "1x H100"} for r in rows], "limits": limits})
    assert got["off"] == {} and got["models"][0]["per"]["task"] == pytest.approx(.65 * 50 - .05)
