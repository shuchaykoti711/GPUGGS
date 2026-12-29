"""Expected values come from docs/math.md."""
from random import Random

import pytest

from gpuggs import Job, Overflow, simulate
from gpuggs.economics import (
    Cloud,
    Option,
    best_by_net_benefit,
    busy,
    carries,
    commit_above,
    engineering_cost,
    level,
    max_regret,
    net_benefit,
    own_gpu,
    ownership_cost,
)


@pytest.mark.parametrize("price,resale,yearly,rate,years,expected", [
    (24_400, 4_880, 2_600, .10, 3, 882.27), (3_600, 0, 1_200, 0, 3, 200.00)])
def test_ownership_check_values(price, resale, yearly, rate, years, expected):
    assert ownership_cost(price, resale, yearly, rate, years) == pytest.approx(expected, abs=.005)


def test_engineering_check_value():
    assert engineering_cost(80, 100, .10, 3) == pytest.approx(256.52, abs=.005)


def test_tiny_discount_rate_approaches_zero_rate():
    assert ownership_cost(3600, 0, 1200, 1e-9, 3) == pytest.approx(200, rel=1e-5)


@pytest.mark.parametrize("bad", [dict(years=0), dict(years=1.5), dict(rate=-.1), dict(price=-1), dict(resale=9999)])
def test_bad_ownership_is_rejected(bad):
    with pytest.raises(ValueError):
        ownership_cost(**{**dict(price=3600, resale=0, yearly=1200, rate=.1, years=3), **bad})


def test_net_benefit_check_value():
    assert net_benefit(2, 10, 6, 100, 120, 500) == 380


def test_net_benefit_without_new_jobs_is_hours_saved_minus_cost():
    assert net_benefit(3, 10, 6, 100, 100, 50) == 3 * 400 - 50


def test_regret_check_values():
    table = {"buy": [-400, 800, 3000], "rent": [300, 1000, 2400], "optimize": [500, 1300, 1800]}
    assert max_regret(table) == {"buy": 900, "rent": 600, "optimize": 1200}


def test_regret_does_not_depend_on_the_baseline():
    table = {"buy": [-400, 800, 3000], "rent": [300, 1000, 2400]}
    moved = {k: [x + c for x, c in zip(row, (1e6, -5, 77))] for k, row in table.items()}
    assert max_regret(moved) == pytest.approx(max_regret(table))


def test_overload_starts_at_95_percent():
    assert carries(.949) and not carries(.95) and not carries(1.2)


def test_the_three_levels_of_load():
    assert [level(x) for x in (.5, .949, .95, .999, 1, 1.4)] == ["normal", "normal", "tight", "tight", "over", "over"]
    assert [busy(x) for x in (.9, .947, .95, .994, .996, 1, 1.4)] == [
        "90%", "just under 95%", "95%", "99%", "just under 100%", "100%", "140%"]


def test_an_option_that_cannot_carry_demand_is_never_best():
    assert best_by_net_benefit({"keep": (0, .7), "buy": (900, .96), "rent": (100, .6)}) == "rent"
    assert best_by_net_benefit({"keep": (0, 1.1), "buy": (900, .96)}) is None


def test_ties_go_to_the_earlier_option():
    assert best_by_net_benefit({"keep": (0, .7), "rent": (0, .6)}) == "keep"


def test_monthly_cash_for_each_kind():
    cloud = Cloud(price=2, fee=3)
    cost = lambda o: o.monthly_cash(gpu_month=882, cloud=cloud, cloud_gpu_hours=100, cloud_jobs=10, rate=.1, years=3)
    assert cost(Option("keep")) == 0 == cost(Option("reschedule", policy="easy"))
    assert cost(Option("buy", add_gpus=2)) == 1764
    assert cost(Option("rent", max_wait_h=4)) == 230
    assert cost(Option("optimize", speedup=1.2, hours=80, wage=100)) == pytest.approx(256.52, abs=.005)


@pytest.mark.parametrize("bad", [
    dict(kind="lease"), dict(kind="buy", add_gpus=0), dict(kind="rent", max_wait_h=-1), dict(kind="optimize", speedup=1),
    dict(kind="optimize", speedup=2, share=0), dict(kind="reschedule", policy="sjf_oracle")])
def test_bad_options_are_rejected(bad):
    with pytest.raises(ValueError):
        Option(**bad)


@pytest.mark.parametrize("option,label", [
    (Option("keep"), "Keep current pool"),
    (Option("buy", add_gpus=1), "Buy 1 GPU"),
    (Option("buy", add_gpus=2), "Buy 2 GPUs"),
    (Option("rent", max_wait_h=4), "Rent after 4 h"),
    (Option("optimize", speedup=1.2), "Optimize code 1.2x"),
    (Option("optimize", speedup=1.5, share=.4), "Optimize code 1.5x (40% of jobs)"),
    (Option("reschedule", policy="easy"), "Switch to backfill")])
def test_labels_say_what_the_option_does(option, label):
    assert option.label == label


def test_quick_ownership_rule_agrees_with_simulation():
    """No waiting and instant cloud: own GPU n only if it is busy often enough."""
    rng, t, jobs = Random(5), 0.0, []
    while t < 60_000:
        t += rng.expovariate(3)
        jobs.append(Job(t, rng.expovariate(1), 1))
    owned_hour, cloud_hour = 1.0, 2.5
    busy = [0.0] * 12                      # P(demand >= n) from the infinite-server view
    steps = sorted([(j.submit, 1) for j in jobs] + [(j.submit + j.runtime, -1) for j in jobs])
    n, last = 0, 0.0
    for at, change in steps:
        for k in range(min(n, 12)):
            busy[k] += at - last
        n, last = n + change, at
    rule = sum(own_gpu(b / last, owned_hour, cloud_hour) for b in busy)
    cost = {}
    for gpus in range(1, 9):
        r = simulate(jobs, gpus, "fcfs", Overflow(0, 0))
        cost[gpus] = gpus * owned_hour + cloud_hour * sum(j.runtime for j, c in zip(jobs, r.cloud) if c) / last
    # Loss systems lose a little of what the rule counts, so allow one GPU either way.
    assert abs(min(cost, key=cost.get) - rule) <= 1


def test_a_committed_rental_is_paid_for_every_hour():
    one = Option("commit", add_gpus=1, price=2, months=12)
    assert one.label == "Commit to 1 GPU for 12 months" and one.physics == Option("buy", add_gpus=1).physics
    pay = lambda used: one.monthly_cash(gpu_month=1, cloud=Cloud(2.89), cloud_gpu_hours=used, cloud_jobs=9, rate=.1, years=3)
    assert pay(0) == pay(500) == 1460
    for bad in ({"add_gpus": 0}, {"months": 0}, {"months": 1.5}, {"price": -1}):
        with pytest.raises(ValueError):
            Option("commit", **{"add_gpus": 1, "price": 2, "months": 12} | bad)


def test_when_committing_beats_paying_by_the_hour():
    assert round(100 * commit_above(2.00, 2.89), 1) == 69.2
    assert commit_above(2, 0) is None
