import hashlib

import pytest

from gpuggs import Job, Workload, error_factor, generate, offered_load, simulate, summarize
from gpuggs.metrics import percentile


def test_same_seed_same_jobs_different_seed_different_jobs():
    w = Workload(days=20)
    assert generate(w, 7) == generate(w, 7) != generate(w, 8)


def test_golden_schedule():
    """Changes only if the generator or engine changes. Update it deliberately, never casually."""
    jobs = generate(Workload(days=30), 7)
    text = "\n".join(",".join(str(int(s)) for s in simulate(jobs, 8, p).starts)
                     for p in ("fcfs", "easy", "easy_oracle", "sjf_oracle"))
    assert (len(jobs), hashlib.sha256(text.encode()).hexdigest()[:16]) == GOLDEN


GOLDEN = (462, "fbbe86f10d872070")


@pytest.mark.parametrize("spec", [Workload(days=20000), Workload(days=5000, sigma=0),
                                  Workload(days=20000, load=.5, sigma=2.5, gpus=16)])
def test_generated_load_matches_the_target(spec):
    got = offered_load(generate(spec, 1), spec.gpus, spec.days * 86400)
    assert got == pytest.approx(spec.load, rel=.03)


def test_estimates_never_undershoot_with_default_padding():
    assert all(j.estimate >= j.runtime for j in generate(Workload(days=60), 3))


@pytest.mark.parametrize("bad", [dict(load=0), dict(gpus=2), dict(sigma=-1), dict(padding=(2, 1)), dict(gpu_mix=())])
def test_bad_workloads_are_rejected(bad):
    with pytest.raises(ValueError):
        Workload(**bad)


def test_offered_load_shows_overload():
    # 70% load plus 50% more work is 105% of the pool
    assert offered_load([Job(0, 70 * 1.5, 1)], 1, 100) == pytest.approx(1.05)


def test_summary_by_hand():
    s = summarize(simulate([Job(0, 100, 1), Job(0, 100, 1)], 1))
    assert (s.mean_wait, s.p95_wait, s.max_wait, s.share_delayed) == (50, 100, 100, .5)
    assert (s.mean_turnaround, s.allocation) == (150, 1.0)


def test_percentile_is_nearest_rank():
    assert percentile(range(1, 101), .95) == 95 and percentile([3], .95) == 3


def test_error_factor_is_symmetric():
    assert error_factor(60, 180) == pytest.approx(2) == error_factor(180, 60)
    assert error_factor(0, 0) == 1
