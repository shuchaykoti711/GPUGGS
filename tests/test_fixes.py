"""Each fix on small pools worked by hand."""
from random import Random

import pytest

from gpuggs import Job
from gpuggs.backtest import Record, replay_window
from gpuggs.fixes import IDLE_DRAWS, Fixes, Settings, Window, growth, may_share, share_gpus, stop_idle, waits, window

HOUR = 3600


def pool(*jobs, gpus=1, usage=None, warm=0):
    return Window(list(jobs), warm, [0.0] * (len(jobs) - warm), gpus, usage or [None] * len(jobs))


def job(submit, hours, gpus=1):
    return Job(submit * HOUR, hours * HOUR, gpus, hours * HOUR)


def total(w, policy="easy", **settings):
    f = Fixes([w], policy, Settings(**settings))
    list(f.steps())
    return f, f.totals()


def test_stopping_a_job_known_to_be_idle():
    """One GPU. A 10 hour job at 0% use, then a 1 hour job. Stopped after 2 hours, the second waits 2 and not 10."""
    f, out = total(pool(job(0, 10), job(0, 1), usage=[(0, None), (90, 50)]))
    assert out["now"]["one"] == 10 and out["idle"]["one"] == 2
    assert out["idle"]["extra"] == 8 * HOUR and out["idle"]["draws"] == 1


def test_use_above_zero_is_not_idle():
    f, out = total(pool(job(0, 10), job(0, 1), usage=[(1, None), (90, 50)]))
    assert "idle" not in out and "0% use" in f.left_out["idle"]


def test_without_usage_random_jobs_are_cut_up_to_the_target():
    w = pool(*(job(i, 3 + i % 5) for i in range(200)), gpus=8)
    work = sum(j.gpus * j.runtime for j in w.jobs)
    for d in range(20):
        jobs, saved = stop_idle(w, .1, Random(d))
        cut = [(a, b) for a, b in zip(w.jobs, jobs) if a != b]
        assert .09 * work < saved <= .1 * work and saved == sum(a.runtime - b.runtime for a, b in cut)
        assert all(b.runtime == 2 * HOUR and a.estimate == b.estimate for a, b in cut)


def test_two_small_jobs_share_one_gpu():
    """One GPU, two 1 hour jobs. In turns, the second waits an hour. Sharing, neither waits and each takes 1.2 hours."""
    _, out = total(pool(job(0, 1), job(0, 1)), share=1, slower=1.2)
    assert out["now"]["one"] == 1 and out["share"]["one"] == 0 and out["share"]["extra"] == pytest.approx(.4 * HOUR)


def test_sharing_can_backfire():
    """Two GPUs. At 1.8x slower, one shared small job holds up the job that needs both GPUs."""
    _, out = total(pool(job(0, 1), Job(1, HOUR, 2, HOUR), gpus=2), share=1, slower=1.8)
    assert out["share"]["many"] - out["now"]["many"] == pytest.approx(.8)


def test_only_small_jobs_share_when_use_is_known():
    w = pool(job(0, 1), job(0, 1), job(0, 1), job(0, 1, 2), job(0, 1), gpus=2, usage=[(5, 5), (5, 50), (5, None), (1, 1), None])
    assert [may_share(w, i) for i in range(5)] == [True, False, False, False, False]
    jobs, _ = share_gpus(w, 1, 1.5, Random(0))
    assert [j.gpus for j in jobs] == [1, 2, 2, 4, 2] and jobs[0].estimate == 1.5 * HOUR


def test_sharing_nothing_changes_nothing():
    rng = Random(4)
    w = pool(*(job(rng.random() * 50, rng.random() * 9 + .1, rng.choice([1, 2, 4])) for _ in range(150)), gpus=6)
    assert waits(w, share_gpus(w, 0, 2, rng)[0], 12, "easy") == waits(w, w.jobs, 6, "easy")


def test_better_time_limits():
    """Two GPUs. A holds one for 4 h, B wants both. C takes 1 h but claims 9, so it is let past only if that is known."""
    c = Job(2, HOUR, 1, 9 * HOUR)
    _, out = total(pool(job(0, 4), Job(1, HOUR, 2, HOUR), c, gpus=2))
    assert out["now"]["one"] == pytest.approx(5, abs=.01) and out["limits"]["one"] == 0


def test_strict_order_is_offered_backfill_instead_of_time_limits():
    f, out = total(pool(job(0, 4), Job(1, HOUR, 2, HOUR), Job(2, HOUR, 1, HOUR), gpus=2), "fcfs")
    assert out["backfill"]["one"] == 0 < out["now"]["one"] and "limits" not in out and "strict order" in f.left_out["limits"]


@pytest.mark.parametrize("gpus, five, ten", [(1, 1, 1), (8, 1, 1), (16, 1, 2), (64, 3, 6), (100, 5, 10)])
def test_growth_is_at_least_one_gpu(gpus, five, ten):
    assert (growth(gpus, .05), growth(gpus, .10)) == (five, ten)
    _, out = total(pool(job(0, 1), gpus=gpus))
    assert ("grow 1" in out) == (five != ten)


def test_jobs_already_there_are_not_changed_or_counted():
    w = pool(job(0, 10), job(0, 1), job(0, 5), warm=2, gpus=1)
    assert stop_idle(w, 1, Random(0))[0][:2] == w.jobs[:2] and share_gpus(w, 1, 2, Random(0))[0][0].gpus == 2
    assert waits(w, w.jobs, 1, "easy") == (11, 0)


def test_window_starts_from_the_recorded_state():
    """The same replay as the backtest."""
    rng, rows, t = Random(1), [], 0
    for _ in range(200):
        t += rng.random() * 2000
        rows.append(Record(Job(t, rng.randrange(60, 9000), rng.choice([1, 1, 2, 4]), 9000), t + rng.choice([0, 0, 500])))
    w, b = window(rows, 60_000, 150_000, 8), replay_window(rows, 60_000, 150_000, 8, "easy")
    assert w.real == b.recorded and sum(waits(w, w.jobs, 8, "easy")) == pytest.approx(sum(b.simulated) / HOUR)


def test_same_seed_same_answer_and_draws_differ():
    rng = Random(2)
    w = pool(*(job(rng.random() * 100, rng.random() * 12 + .1) for _ in range(150)), gpus=8)
    (_, a), (_, b) = total(w), total(w)
    assert a == b and a["idle"]["draws"] == IDLE_DRAWS and a["idle"]["low"] < a["idle"]["high"]


def test_with_peak_memory_only_pairs_that_fit_share():
    """An 80 GB GPU at 90%. 30 + 40 fits, 40 + 40 does not, and 75 can never share."""
    def run(*peaks, **settings):
        w = pool(*(job(0, 1) for _ in peaks))
        f, out = total(Window(w.jobs, 0, w.real, 1, w.usage, list(peaks)), share=1, slower=1.2, **settings)
        return f, out.get("share")
    f, got = run(30, 40)
    assert f.could == 2 and got["one"] == 0 and got["extra"] == pytest.approx(.4 * HOUR)
    for peaks in ((40, 40), (75, 10), (30, None)):
        f, got = run(*peaks)
        assert f.could == 0 and got is None and "fit" in f.left_out["share"]
    assert run(40, 40, gpu_gb=100)[0].could == 2 and run(40, 40, fill=1)[0].could == 2
    f, got = run(30, 40, 75)
    assert f.could == 2 and f.ones == 3 and got["one"] == pytest.approx(1.2)       # the third waits for both


def test_busy_jobs_do_not_share_even_when_memory_fits():
    w = pool(job(0, 1), job(0, 1), usage=[(90, 10), (5, 90)])
    f, _ = total(Window(w.jobs, 0, w.real, 1, w.usage, [10, 10]), share=1)
    assert f.could == 0
