"""What one job cost the others, on lines short enough to work out by hand."""
import json

from logs import csv_text, history

from gpuggs import Job
from gpuggs.bridge import Session
from gpuggs.fixes import Window
from gpuggs.jobcost import JobCosts, added, largest, total_wait

HOUR = 3600


def window(*jobs, gpus=1, warm=0):
    jobs = [Job(s * HOUR, r * HOUR, g, estimate=r * HOUR) for s, r, g in jobs]
    return Window(jobs, warm, [0] * (len(jobs) - warm), gpus, [None] * len(jobs))


def test_by_hand():
    # One GPU. The long job runs 0 to 10, so the next two wait 9 hours each. Without it neither waits.
    w = window((0, 10, 1), (1, 1, 1), (2, 1, 1))
    assert largest(w, 1) == [0] and total_wait(w, "easy") == 18
    assert added(w, 0, "easy") == 18 and added(w, 1, "easy") == 1
    assert added(w, 0, "easy", later=24 * HOUR) == 0       # a day later nobody is behind it


def test_its_own_wait_does_not_count_and_older_jobs_are_not_blamed():
    w = window((0, 5, 1), (1, 10, 1), (2, 1, 1), warm=1)
    # The second job waits 4 hours itself. It holds the third from 5 to 15, which is 10 hours.
    assert largest(w, 5) == [1, 2] and added(w, 1, "easy") == 10


def test_five_rows_and_no_names():
    jobs = [(0, 200, 1), *((i, 1, 1) for i in range(1, 30))]
    c = JobCosts([window(*jobs)], "easy")
    assert list(c.steps()) == list(range(1, 28)) and c.done
    v = c.view()
    assert len(v["rows"]) == 5 and v["tried"] == 20 and v["rows"][0]["hours"] == 200
    assert v["line"].startswith("One 1-GPU job on 1 January added about") and "This job may have been worth it" in v["notes"][0]
    assert v["rows"] == sorted(v["rows"], key=lambda r: -r["added_h"])


def test_a_day_without_followers_is_not_tried():
    """Moving a job past the end of the period would look free only because nobody comes after it."""
    c = JobCosts([window((0, 10, 1), (1, 1, 1), (30, 1, 1))], "easy")
    list(c.steps())
    assert not c.moved and c.view()["later"] == ""


def test_the_main_answer_comes_first():
    jobs, starts = history(days=60, load=.8)
    s = Session()
    s.read_log(csv_text(jobs, starts))
    s.diagnose('{"gpus": 8}')
    early = None
    while s.diagnose_step():
        v = json.loads(s.diagnosed())
        if v["ranked"] and not v["finished"]:
            early = early or v
    done = json.loads(s.diagnosed())
    later = ("slowed", "range", "tried", "holds")       # the other slowdowns are replayed after the ranking
    ranked = lambda x: ({k: ranked(y) for k, y in x.items() if k not in later} if isinstance(x, dict) else
                        [ranked(y) for y in x] if isinstance(x, list) else x)
    assert ranked(early["fixes"]) == ranked(done["fixes"]) and not early["one_job"]["line"]
    assert done["finished"] and done["one_job"]["line"]
    page = s.why_report(json.dumps({"view": done, "name": "x", "form": "html"}))
    assert "What one job cost everyone else" in page and "u0" not in json.dumps(done["one_job"])
