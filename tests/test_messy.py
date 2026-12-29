"""Exports people really have, in tests/logs. The pool there has 32 GPUs."""
import json
from pathlib import Path

import pytest
from logs import csv_text, history

from gpuggs.bridge import Session
from gpuggs.cli import main
from gpuggs.diagnose import hurt_table, judge
from gpuggs.fixcost import cost
from gpuggs.fixes import under
from gpuggs.importer import SACCT, SLICE, Columns, ImportProblem, kind_in, prepare, read_log
from gpuggs.modelpick import EXAMPLE, analyze
from gpuggs.reliability import by_size
from gpuggs.scenario import DEFAULT

LOGS = Path(__file__).parent / "logs"
EXAMPLES = Path(__file__).parents[1] / "web/src/generated/examples"


def run(name, gpus=32, **ask):
    """A finished diagnosis, or the reason there is none."""
    s = Session()
    file = LOGS / name if (LOGS / name).exists() else EXAMPLES / name
    info = json.loads(s.read_log(file.read_text()))
    if info["error"]:
        return info
    first = json.loads(s.diagnose(json.dumps({"gpus": gpus, **ask})))
    if first["error"]:
        return first
    while s.diagnose_step():
        pass
    return json.loads(s.diagnosed())


def fix(v, id):
    return next(r for r in v["fixes"]["rows"] if r["id"] == id)


def guess(v, id):
    return next(r for r in v["fixes"]["could"] if r["id"] == id)


def said(capsys, *args):
    """What the command line prints, and its exit code."""
    code = main([str(LOGS / a) if (LOGS / str(a)).is_file() else str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out + out.err


# 1. Total time from submit to finish ranks the fixes.

def shared(name, gpus, slower, **ask):
    """Half of the one-GPU jobs share."""
    v = run(name, gpus, slower=slower, share_range=[.5, .5], **ask)
    return v, guess(v, "share")["ends"][0]


@pytest.mark.parametrize("slower, added, sooner", [(1.2, 190, 106), (1.5, 475, -179), (1.8, 759, -463)])
def test_sharing_that_makes_jobs_finish_later_does_not_win(slower, added, sooner):
    v, r = shared("clean.txt", 32, slower)
    assert (round(v["fixes"]["now_h"] - r["waited_h"]), round(r["run_h"])) == (296, added)
    assert r["total_h"] == pytest.approx(sooner, abs=1) and r["later"] == (sooner < 0)
    assert ("Waiting falls, but jobs finish later overall." in r["trade"]) == r["later"]


def test_sharing_on_the_backfill_example_is_414_hours_worse():
    v, r = shared("example-line.csv", 16, 1.2, policy="fcfs")
    assert (round(v["fixes"]["now_h"] - r["waited_h"]), round(r["run_h"]), round(r["total_h"])) == (353, 767, -414)


def test_a_fix_that_finishes_later_is_never_the_answer():
    row = lambda id, cut, gain, add=0: {"id": id, "name": id.capitalize(), "gpus": add > 0, "add": add, "cut": cut, "gain": gain,
                                        "later": gain < 0, "words": f"{cut:.0%} less"}
    got = cost([row("grow 0", .1, .1, 1), row("idle", .06, .06), row("share", .5, -.2)])
    assert got["lead"] is None and got["answer"].startswith("Grow 0 would help most")
    assert "Share: waiting falls by 50%, but jobs finish later overall." in got["answer"] and "Share" not in got["line"]


def test_fixes_are_ranked_by_total_time_and_stopped_jobs_are_not_a_gain():
    v = run("clean.txt")
    gains = [r["total_h"] for r in v["fixes"]["rows"]]
    assert gains == sorted(gains, reverse=True)
    idle = guess(v, "idle")["ends"][-1]
    assert idle["run_h"] == 0 and idle["stopped"] > 0
    assert idle["total_h"] == pytest.approx(v["fixes"]["now_h"] - idle["waited_h"], abs=.01)
    s = Session()
    page = s.why_report(json.dumps({"view": v, "name": "x", "form": "md"}))
    assert "Submit to finish" in page and "jobs stopped" in page


# 2. A guess is listed apart and is never the main answer.

def test_without_gpu_use_sharing_and_idle_jobs_are_only_listed():
    v = run("clean.txt")
    f = v["fixes"]
    assert not {"idle", "share"} & {r["id"] for r in f["rows"]} and {r["id"] for r in f["could"]} == {"idle", "share"}
    assert [e["at"] for e in guess(v, "share")["ends"]] == [.1, .75] and [e["at"] for e in guess(v, "idle")["ends"]] == [.01, .06]
    assert f["costs"]["lead"] is None and "shar" not in f["answer"] and "idle" not in f["answer"]
    assert "record how much of its GPUs" in f["measure"]
    assert {"idle", "share"} <= {r["id"] for r in f["costs"]["rows"]}        # they still have a price


def test_the_guesses_can_be_changed_and_an_old_setting_still_counts():
    v = run("clean.txt", share_range=[.2, .4], won_back=.05)
    assert [e["at"] for e in guess(v, "share")["ends"]] == [.2, .4] and [e["at"] for e in guess(v, "idle")["ends"]] == [.05]
    assert "share_range must be" in run("clean.txt", share_range=[.4, .2])["error"]


def test_with_gpu_use_they_are_ranked():
    v = run("example-idle.csv", 24)
    assert v["fixes"]["could"] == [] and fix(v, "idle")["draws"] == 1 and v["fixes"]["costs"]["lead"]["id"] == "idle"


def test_the_command_line_says_they_are_guesses(capsys):
    code, out = said(capsys, "diagnose", "clean.txt", "--gpus", 32)
    assert code == 0 and "Could help, but your log cannot show how much" in out and "10% of one-GPU jobs sharing, a guess" in out
    code, out = said(capsys, "diagnose", "clean.txt", "--gpus", 32, "--share", "0.1", "--won-back", "0.02,0.04")
    assert "10% of one-GPU jobs sharing" in out and "75%" not in out and "4% of GPU time held by idle jobs" in out


# 3. More than one GPU type.

def test_two_gpu_types_stop_until_one_is_picked(capsys):
    code, out = said(capsys, "diagnose", "twotypes.txt", "--gpus", 32)
    assert code == 2 and "a100 (394 jobs), v100 (197 jobs)" in out and "--gpu-type a100" in out and "--gpu-type all" in out
    assert "2 GPU types" in run("twotypes.txt")["error"] and "no GPU type named" in run("twotypes.txt", gpu_type="h100")["error"]
    one = run("twotypes.txt", gpu_type="v100")
    assert one["why"]["left_out"] == [{"what": "on a100 GPUs", "jobs": 394}] and one["mixed"] is None
    assert any("must count only those" in x for x in one["warnings"])


def test_types_are_combined_only_on_purpose_and_with_a_warning(capsys):
    both = run("twotypes.txt", gpu_type="all")
    assert "a100, v100" in both["mixed"] and "may be wrong" in both["mixed"]
    code, out = said(capsys, "diagnose", "twotypes.txt", "--gpus", 32, "--gpu-type", "all")
    assert code == 0 and "2 GPU types are combined" in out.split("How well this matches")[0]
    page = Session().why_report(json.dumps({"view": both, "name": "x", "form": "md"}))
    assert "2 GPU types are combined" in page


def test_the_app_sees_the_types_of_each_partition():
    info = json.loads(Session().read_log((LOGS / "twotypes.txt").read_text()))
    assert [(t["name"], t["jobs"]) for t in info["partitions"][0]["types"]] == [("a100", 394), ("v100", 197)]
    assert all(0 < t["peak_gpus"] <= 32 for t in info["partitions"][0]["types"])


def test_the_dollar_side_asks_too():
    s = Session()
    s.read_log((LOGS / "twotypes.txt").read_text())
    raw = DEFAULT | {"pool": {"gpus": 32, "policy": "easy"}, "workload": {"kind": "import"}}
    assert "2 GPU types" in json.loads(s.set_scenario(json.dumps(raw)))["error"]
    assert json.loads(s.set_scenario(json.dumps(raw | {"workload": {"kind": "import", "gpu_type": "all"}})))["error"] is None


# 4. Slices of a GPU.

@pytest.mark.parametrize("tres, kind, cut", [
    ("gres/gpu:1g.10gb=1,gres/gpu=1", "1g.10gb", True), ("gres/gpu:a100_1g.5gb=1", "a100_1g.5gb", True), ("gres/gpu=2", "", False),
    ("gres/gpu:nvidia_a100_3g.20gb=1", "nvidia_a100_3g.20gb", True), ("gres/gpu:v100-16gb=2,gres/gpu=2", "v100-16gb", False)])
def test_slices_are_told_from_types(tres, kind, cut):
    assert kind_in(tres) == kind and bool(SLICE.search(kind)) == cut


def test_slices_stop_and_can_be_left_out(capsys):
    code, out = said(capsys, "diagnose", "mig.txt", "--gpus", 32)
    assert code == 2 and "200 jobs use a slice of a GPU: 1g.10gb" in out and "not modeled" in out and "--no-slices" in out
    assert "GPUs in use, but" not in out        # it said the pool size was wrong
    plain, kept = run("clean.txt"), run("mig.txt", no_slices=True)
    assert kept["why"]["left_out"] == [{"what": "on a slice of a GPU", "jobs": 200}]
    assert kept["fixes"]["answer"] == plain["fixes"]["answer"] and kept["why"]["waited_h"] == plain["why"]["waited_h"]


# 5. People who gave up.

def test_everything_left_out_is_listed_and_waiting_of_cancelled_jobs_is_apart():
    v, plain = run("messy.txt"), run("clean.txt")
    assert {x["what"]: x["jobs"] for x in v["why"]["left_out"]} == {
        "still running": 5, "still waiting in line": 8, "cancelled or ended before they started": 90, "no GPU, CPU only": 40}
    gone = v["why"]["gave_up"]
    assert (gone["jobs"], gone["timed"], gone["gpus"]) == (90, 90, None) and gone["waited_h"] == pytest.approx(589.7, abs=.1)
    assert "GPU count is unknown" in gone["words"] and "ReqTRES" in gone["words"]
    assert v["why"]["waited_h"] == plain["why"]["waited_h"] and v["fixes"]["answer"] == plain["fixes"]["answer"]


HEAD = "JobIDRaw|User|Partition|Submit|Eligible|Start|End|ElapsedRaw|State|AllocTRES|ReqTRES\n"
RAN = "1|a|gpu|2026-01-01T00:00:00|2026-01-01T00:00:00|2026-01-01T00:00:00|2026-01-01T02:00:00|7200|COMPLETED|gres/gpu=1|gres/gpu=1\n"


def gone(end="2026-01-01T03:00:00", asked="cpu=4,gres/gpu=2", start="None"):
    row = f"2|a|gpu|2026-01-01T00:00:00|2026-01-01T01:00:00|{start}|{end}|0|CANCELLED by 5||{asked}\n"
    return prepare(read_log(HEAD + RAN + row), 4).quality


def test_requested_gpus_are_used_for_a_job_that_never_started():
    q = gone()
    assert q["gave_up"]["gpus"] == 2 and q["gave_up"]["waited_h"] == 2 and "unknown" not in q["gave_up"]["words"]
    assert gone(asked="cpu=4")["gave_up"] is None and gone(asked="cpu=4")["dropped"] == {"no GPUs": 1}
    assert gone(start="2026-01-01T03:00:00")["gave_up"]["jobs"] == 1       # how old versions of Slurm write it


def test_without_an_end_time_only_the_count_is_shown():
    q = gone(end="Unknown")
    assert q["gave_up"]["waited_h"] is None and "how long they waited is unknown" in q["gave_up"]["words"]


def test_the_command_asks_for_requested_gpus():
    assert SACCT.endswith("AllocTRES,ReqTRES")
    root = Path(__file__).parents[1]
    for file in ("web/src/importer.tsx", "docs/usage.md", "docs/spec.md"):
        assert "AllocTRES,ReqTRES,AdminComment" in (root / file).read_text(), file


# 13 and 14. Partitions and pool size on the command line.

def test_partitions_are_named_with_the_flag(capsys):
    code, out = said(capsys, "diagnose", "twoparts.txt", "--gpus", 32)
    assert code == 2 and "gpu (591 jobs), gpu-short (300 jobs)" in out and "--partition gpu-short" in out


@pytest.mark.parametrize("command", ["diagnose", "check"])
def test_a_pool_size_is_suggested_as_a_guess(capsys, command):
    code, out = said(capsys, command, "clean.txt")
    assert code == 2 and "--gpus 32 is a first guess" in out and "Check it" in out
    assert "At most 32 were in use at once" in run("clean.txt", 20)["error"]


# 15. Other column names.

def test_a_kubernetes_export_is_read_as_it_is():
    v = run("k8s.csv")
    assert v["error"] is None and v["why"]["jobs"] == run("clean.txt")["why"]["jobs"]
    log = read_log((LOGS / "k8s.csv").read_text())
    assert log.renamed["submit"] == "created_at" and log.renamed["gpus"] == "gpu_count" and log.renamed["user"] == "namespace"


@pytest.mark.parametrize("head", ["queued_at,Started At,End Time,num_gpus", "Submit-Time,start_time,finished,nGPUs",
                                  "submit,start,end,gpus"])
def test_common_names_are_known(head):
    assert [r.runtime for r in read_log(f"{head}\n0,60,160,2\n").rows] == [100]


def test_the_real_name_wins_and_run_times_need_a_unit():
    log = read_log("created_at,submit,start,end,gpus\n5,0,60,160,2\n")
    assert log.rows[0].submit == 0 and log.renamed == {}
    with pytest.raises(ImportProblem, match="runtime_s"):
        read_log("submit,duration,gpus\n0,5,1\n")        # minutes or seconds?


def test_other_columns_can_be_matched_by_hand(tmp_path, capsys):
    text = (LOGS / "k8s.csv").read_text().replace("created_at", "born").replace("gpu_count", "cards")
    with pytest.raises(Columns) as problem:
        read_log(text)
    assert problem.value.missing == ["submit", "gpus"] and "born" in problem.value.found
    assert "Columns found: name," in str(problem.value)
    path = tmp_path / "odd.csv"
    path.write_text(text)
    assert main(["diagnose", str(path), "--gpus", "32"]) == 2 and "--column submit=YOUR_COLUMN" in capsys.readouterr().err
    assert main(["diagnose", str(path), "--gpus", "32", "--column", "submit=born", "--column", "gpus=cards"]) == 0
    s = Session()
    assert json.loads(s.look(json.dumps({"log": text})))["missing"] == ["submit", "gpus"]
    info = json.loads(s.look(json.dumps({"log": text, "columns": {"submit": "born", "gpus": "cards"}})))
    assert s.raw_log is None and info["partitions"][0]["peak_gpus"] == 32
    kept = info["header"] + "\n" + text.split("\n", 1)[1]
    assert read_log(kept).rows == read_log((LOGS / "k8s.csv").read_text()).rows
    with pytest.raises(ImportProblem, match="no column named 'nope'"):
        read_log(text, columns={"submit": "nope"})


# 16. sacct without -P.

def test_sacct_without_p_says_so(capsys):
    code, out = said(capsys, "diagnose", "human.txt", "--gpus", 32)
    assert code == 2 and "This looks like sacct without -P. Run it again with -P." in out and SACCT in out


# 8. A good match over all jobs can hide a bad one for a kind of job.

def judged(one=900, many=100):
    """Hours in the file: one-GPU jobs waited 10 minutes and replay at 20. The others waited 120 and replay at 30."""
    return judge(by_size([one, many], [one / 6, many * 2], [one / 3, many / 2]))


def test_errors_that_cancel_out_are_seen():
    m = judged()
    assert [round(r["real_h"] * 60) for r in m["rows"]] == [10, 120, 21] and round(m["rows"][-1]["replayed_h"] * 60) == 21
    assert m["ok"] and m["failed"] == ["Multi-GPU jobs"] and "gets multi-gpu jobs wrong" in m["warning"]
    assert "not how close the savings are" in m["words"]
    few = judged(180, 19)
    assert few["failed"] == [] and few["warning"] == "" and "fewer than 20" in few["words"]


def cancelling():
    """A log that a replay repeats, except that multi-GPU jobs that started at once really had waited 8 more hours."""
    head, *rows = csv_text(*history(days=60, load=.7)).strip().split("\n")
    split = [r.split(",") for r in rows]
    for c in split:
        if int(c[4]) > 1 and float(c[2]) - float(c[1]) < 3600:
            c[1] = str(int(float(c[1])) - 8 * 3600)
    return "\n".join([head, *map(",".join, split)]) + "\n"


def test_no_savings_for_a_kind_of_job_that_failed():
    s = Session()
    s.read_log(cancelling())
    s.diagnose(json.dumps({"gpus": 8}))
    while s.diagnose_step():
        pass
    v = json.loads(s.diagnosed())
    assert v["match"]["ok"] and v["match"]["failed"] == ["Multi-GPU jobs"]
    assert all(r["many_cut"] is None and r["hurt"]["big_h"] is None and r["one_cut"] is not None for r in v["fixes"]["rows"])
    page = s.why_report(json.dumps({"view": v, "name": "x", "form": "md"}))
    assert page.index("gets multi") < page.index("How well this matches") and "not shown" in page


def test_a_fix_that_rests_on_the_failed_kind_is_never_the_answer():
    def row(id, cut, **more):
        return {"id": id, "name": id.capitalize(), "gpus": False, "add": 0, "cut": cut, "words": f"{cut:.0%} less"} | more
    got = cost([row("backfill", .5, weak=True), row("idle", .2)])
    assert got["lead"]["id"] == "idle" and "Backfill" not in got["answer"] + got["line"]
    assert "No fix can be the main answer" in cost([row("backfill", .5, weak=True)])["answer"]


# 9. Plain words for the split.

def test_nothing_is_called_a_real_shortage():
    root = Path(__file__).parents[1]
    for folder in ("src", "web/src", "docs", "studies", "."):
        files = (root / folder).glob("*.md") if folder == "." else (x for x in (root / folder).rglob("*") if x.is_file())
        for file in files:
            if file.suffix in (".py", ".ts", ".tsx", ".md", ".json", ".html"):
                assert "real shortage" not in file.read_text(), file


# 10. Who loses.

def test_every_fix_says_who_waits_longer():
    v = run("clean.txt")
    f = v["fixes"]
    ends = [e for r in f["could"] for e in r["ends"]]
    for r in f["rows"] + ends:
        h = r["hurt"]
        assert 0 <= h["longer"] <= 1 and h["most_h"] >= 0 and h["big_h"] > 0
    assert f["hurt"]["jobs"] == 590 and f["hurt"]["big"] >= 20
    head, rows = hurt_table(f)
    assert len(head) == 4 and len(rows) == 1 + len(f["rows"]) + len(ends)


def test_a_small_group_is_left_out():
    """Ten one-GPU jobs on one GPU: too few to say who waits longer."""
    s = Session()
    s.read_log("submit,start,runtime_s,gpus\n0,0,1,1\n" + "".join(f"10,{10 + i * 3600},3600,1\n" for i in range(10)))
    s.diagnose(json.dumps({"gpus": 1}))
    while s.diagnose_step():
        pass
    f = json.loads(s.diagnosed())["fixes"]
    assert f["hurt"]["longer"] is None and all(set(r["hurt"].values()) == {None} for r in f["rows"])


def test_the_95_in_100_number_by_hand():
    assert under(range(1, 101)) == 95 and under([5]) == 5 and under([]) == 0


# 11. Two questions with two answers.

def test_the_model_picker_says_which_question_each_line_answers():
    got = analyze(EXAMPLE | {"tasks": 3000})
    assert got["state"] == "enough" and got["verdict"].startswith("You know enough to pick a plan.")
    assert got["gap"]["words"].startswith("You cannot yet say which model is more accurate.")
    assert "close to call" not in json.dumps(got)
