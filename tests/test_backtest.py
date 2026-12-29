from gpuggs import Job
from gpuggs.backtest import Record, replay_window, with_history_estimates


def test_replay_starts_from_recorded_state():
    log = [Record(Job(0, 100, 1), 0),      # still has 50 s to run at t=50
           Record(Job(10, 30, 1), 100),    # queued at t=50
           Record(Job(60, 5, 1), 130)]     # the only scored job
    r = replay_window(log, 50, 200, 1, "fcfs")
    assert r.recorded == [70] and r.simulated == [70] and r.too_large == 0


def test_replay_reports_jobs_that_cannot_fit():
    r = replay_window([Record(Job(0, 5, 4), 0), Record(Job(1, 5, 1), 5)], 0, 10, 2, "fcfs")
    assert (r.recorded, r.simulated, r.too_large) == ([4], [0], 1)


def test_recorded_and_simulated_waits_are_of_the_same_jobs():
    # The 9-GPU job waited 1,000 s for real. It cannot run here, so its wait must not count against the engine.
    fits = [Record(Job(i * 10, 5, 1), i * 10 + i) for i in range(6)]
    with_large = replay_window([*fits, Record(Job(12, 5, 9), 1012)], 0, 100, 4, "fcfs")
    without = replay_window(fits, 0, 100, 4, "fcfs")
    assert with_large.recorded == without.recorded == [0, 1, 2, 3, 4, 5]
    assert with_large.simulated == without.simulated
    assert (with_large.too_large, without.too_large) == (1, 0)


def test_history_uses_only_jobs_already_finished():
    log = [Record(Job(0, 10, 1, user="a"), 0),
           Record(Job(5, 99, 1, user="a"), 5),     # first job not finished yet
           Record(Job(10, 1, 1, user="a"), 10),    # sees the 10 s job, not the 99 s one
           Record(Job(200, 1, 2, user="a"), 200),  # no 2-GPU history: falls back to any size
           Record(Job(200, 1, 1, user="b"), 200)]
    assert [r.job.estimate for r in with_history_estimates(log, default=7)] == [7, 7, 10, 99, 7]


def test_changing_the_future_does_not_change_an_estimate():
    early = [Record(Job(i * 10, 5, 1, user="a"), i * 10) for i in range(5)]
    late = lambda d: Record(Job(100, d, 1, user="a"), 100)
    one, two = (with_history_estimates(early + [late(d)]) for d in (1, 9999))
    assert [r.job.estimate for r in one] == [r.job.estimate for r in two]
