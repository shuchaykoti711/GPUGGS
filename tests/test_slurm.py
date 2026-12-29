"""Slurm-style order against hand checks and a slow second version."""
import json
import sys
from pathlib import Path
from random import Random

import pytest

from gpuggs import Job, simulate

STUDY = Path(__file__).parents[1] / "studies/slurm_order"
sys.path.insert(0, str(STUDY))
from slurm import CLASSIC, DAY, FAIR_TREE, Priority, classic, faded, fair_tree, past_use, score, slurm_order  # noqa: E402

HOUR = 3600
P = Priority(1500, 1000, 4 * DAY, 7 * DAY, CLASSIC)


@pytest.mark.parametrize("days, use, want", [(2, .5, 1000), (1, .1, 1132.86), (6, .5, 1750)])
def test_scores_by_hand(days, use, want):
    assert score(P, days * DAY, classic(use, .25)) == pytest.approx(want, abs=.005)


def test_use_fades_by_hand():
    assert faded(100, 14 * DAY, 7 * DAY) == 25
    # 100 GPU-hours in one short burst, seen 14 days later. A run has a length, so this is only close to 25.
    assert past_use([("a", 100, 0, HOUR)], 14 * DAY + HOUR / 2, 7 * DAY)["a"] / HOUR == pytest.approx(25, abs=.001)
    assert past_use([("a", 2, 0, 10 * HOUR)], 5 * HOUR, 1e12) == {"a": pytest.approx(10 * HOUR, rel=1e-6)}      # only what has run


def test_fair_tree_ranks_and_ties():
    same = dict.fromkeys("abcd", .25)
    assert fair_tree({"a": .5, "b": .1, "c": .4, "d": 0}, same) == {"d": 1, "b": .75, "c": .5, "a": .25}
    assert fair_tree({"a": .5, "b": 0, "c": .5, "d": 0}, same) == {"b": 1, "d": 1, "a": .5, "c": .5}
    # Twice the share makes up for twice the use.
    assert fair_tree({"a": .5, "b": .25, "c": .25}, {"a": .5, "b": .25, "c": .25}) == {"a": 1, "b": 1, "c": 1}


def test_order_by_hand():
    """2 GPUs busy until 10. The heavy user's job came first, but the light user's goes first."""
    p = Priority(1, 1000, method=CLASSIC, every=1e9)
    jobs = [Job(0, 10, 2, 10, "heavy"), Job(1, 5, 2, 5, "heavy"), Job(2, 5, 2, 5, "light")]
    assert slurm_order(jobs, 2, p).starts == (0, 15, 10)
    assert simulate(jobs, 2, "easy").starts == (0, 10, 15)


def workload(rng, users="abc", most=26):
    gpus = rng.choice((2, 4, 8))
    out = []
    for _ in range(rng.randint(1, most)):
        run = rng.randint(1, 25)
        out.append(Job(rng.randint(0, 60), run, rng.randint(1, gpus), max(1, run + rng.randint(-8, 12)), rng.choice(users)))
    return out, gpus


@pytest.mark.parametrize("method", [CLASSIC, FAIR_TREE])
def test_without_fairshare_it_is_todays_backfill(method):
    rng = Random(method)
    for _ in range(300):
        jobs, gpus = workload(rng)
        p = Priority(rng.choice((0, 1500)), 0, rng.choice((5, 1000)), 30, method, rng.choice((3, 1e9)))
        assert slurm_order(jobs, gpus, p).starts == simulate(jobs, gpus, "easy").starts


def slow(jobs, gpus, p):
    """Written apart from the engine: whole-second steps, use added up from scratch, everyone looked at every time."""
    starts, users, t = {}, sorted({j.user for j in jobs}), 0
    last = None
    while len(starts) < len(jobs):
        ends = {starts[i] + jobs[i].runtime for i in starts}
        event = t in ends or any(j.submit == t for j in jobs)
        waiting = [i for i, j in enumerate(jobs) if i not in starts and j.submit <= t]
        running = [i for i in starts if starts[i] + jobs[i].runtime > t]
        free = gpus - sum(jobs[i].gpus for i in running)
        if waiting and free and (event or (last is not None and t - last == p.every)):
            used = dict.fromkeys(users, 0.0)
            for i, s in starts.items():
                steps = 200
                a, b = s, min(t, s + jobs[i].runtime)
                h = (b - a) / steps
                used[jobs[i].user] += sum(jobs[i].gpus * h * .5 ** ((t - (a + (n + .5) * h)) / p.half_life) for n in range(steps))
            whole, share = sum(used.values()) or 1, 1 / len(users)
            if p.method == CLASSIC:
                fair = {u: .5 ** (used[u] / whole / share) for u in users}
            else:
                fair = {u: 1 - sum(used[v] < used[u] * (1 - 1e-6) for v in users) / len(users) for u in users}
            points = lambda i: p.age_weight * min(1, (t - jobs[i].submit) / p.longest_age) + p.fairshare_weight * fair[jobs[i].user]
            queue = sorted(waiting, key=lambda i: (-points(i), jobs[i].submit, i))
            while queue and jobs[queue[0]].gpus <= free:
                i = queue.pop(0)
                starts[i] = t
                running.append(i)
                free -= jobs[i].gpus
            if queue and free:
                back = sorted((max(starts[i] + jobs[i].estimate, t), jobs[i].gpus) for i in running)
                when = next(e for e, _ in back if free + sum(g for f, g in back if f <= e) >= jobs[queue[0]].gpus)
                spare = free + sum(g for f, g in back if f <= when) - jobs[queue[0]].gpus
                for i in queue[1:]:
                    fits = t + jobs[i].estimate <= when
                    if jobs[i].gpus <= free and (fits or jobs[i].gpus <= spare):
                        starts[i] = t
                        free -= jobs[i].gpus
                        spare -= 0 if fits else jobs[i].gpus
            left = any(i not in starts for i in waiting)
            last = t if left and free else None
        elif event:
            last = None
        t += 1
    return tuple(starts[i] for i in range(len(jobs)))


@pytest.mark.parametrize("method", [CLASSIC, FAIR_TREE])
def test_matches_a_slow_second_version(method):
    rng, moved = Random(f"slow {method}"), 0
    for _ in range(60):
        jobs, gpus = workload(rng, most=16)
        p = Priority(1500.7, 1000.3, 97, 41, method, rng.choice((7, 10 ** 9)))
        got = slurm_order(jobs, gpus, p).starts
        assert got == slow(jobs, gpus, p)
        moved += got != simulate(jobs, gpus, "easy").starts
    assert moved > 15       # the rule does something


@pytest.mark.parametrize("method", [CLASSIC, FAIR_TREE])
def test_a_heavy_user_does_not_hold_up_light_ones_and_nobody_waits_forever(method):
    """One user hands in 400 jobs at once. Another hands in one every 6 hours."""
    p = Priority(1500, 1000, 4 * DAY, 7 * DAY, method)
    jobs = [Job(0, 4 * HOUR, 1, 4 * HOUR, "heavy") for _ in range(400)]
    jobs += [Job(6 * HOUR * n, 4 * HOUR, 1, 4 * HOUR, "light") for n in range(1, 60)]
    fair, plain = slurm_order(jobs, 4, p).waits, simulate(jobs, 4, "easy").waits
    # Old heavy jobs reach 1,500 points and a new light one starts with at most 1,000. Fairshare differs by at least 500 here, so
    # after 1,000 / 1,500 of 4 days the light job is ahead. Then it needs one GPU, and one comes back within 4 hours.
    assert max(fair[400:]) <= 4 * DAY * 1000 / 1500 + 4 * HOUR < 3 * DAY
    assert max(plain[400:]) > 13 * DAY
    # With fairshare worth more than age, light jobs hardly wait.
    eager = Priority(1000, 10_000, 4 * DAY, 7 * DAY, method)
    assert max(slurm_order(jobs, 4, eager).waits[400:]) <= 4 * HOUR
    # A full line of light users cannot keep the heavy one out: a job that waited 4 days beats a new one at any fairshare.
    crowd = [Job(0, 4 * HOUR, 4, 4 * HOUR, "heavy"), Job(1, 4 * HOUR, 4, 4 * HOUR, "heavy")]
    crowd += [Job(2 + n * 3 * HOUR, 4 * HOUR, 4, 4 * HOUR, f"light {n % 30}") for n in range(400)]
    assert slurm_order(crowd, 4, p).waits[1] < 5 * DAY


def test_it_starts_from_what_came_before():
    """b's job is older, but b used the pool before this log began."""
    p = Priority(1, 1000, method=CLASSIC)
    jobs = [Job(0, 10, 2, 10, "c"), Job(0, 5, 2, 5, "b"), Job(0, 5, 2, 5, "a")]
    assert slurm_order(jobs, 2, p, running=1).starts == (0, 10, 15)
    assert slurm_order(jobs, 2, p, running=1, past={"b": 1000}).starts == (0, 15, 10)
    # With no fairshare, the one in line for longer goes first.
    old = Priority(1, 0, longest_age=100)
    assert slurm_order(jobs, 2, old, running=1, since=[0, -5, -50]).starts == (0, 15, 10)


def test_bad_settings():
    for bad in (dict(method="x"), dict(half_life=0), dict(age_weight=-1), dict(shares={"a": 0})):
        with pytest.raises(ValueError):
            Priority(**bad)


def test_the_study_says_what_its_results_say():
    root = STUDY.parents[1]
    got, words = json.loads((STUDY / "results/summary.json").read_text()), (STUDY / "README.md").read_text()
    assert got["better"] is False and got["picked_on_first_half"] == "fair_tree, by user"
    new, old = (got["second_half"][k]["all"] for k in ("fair_tree, by user", "arrival order"))
    assert f"{new['typical_miss']:.2f}x against {old['typical_miss']:.2f}x" in words
    assert f"{new['within_2x'] * 12:.0f} of 12 against {old['within_2x'] * 12:.0f} of 12" in words
    # The README and the Research page quote the same results.
    page, front = json.loads((STUDY / "research.json").read_text()), (root / "README.md").read_text()
    said = f"{old['typical_miss']:.2f}x and was within 2x in {old['within_2x'] * 12:.0f} of 12"
    assert said in page["answer"] and f"{got['jobs']:,}" in page["method"]
    for method in ("arrival order", "fair_tree, by user", "fair_tree, by account", "classic, by user", "classic, by account"):
        x = got["second_half"][method]["all"]
        assert f"{x['typical_miss']:.2f}x | {x['within_2x'] * 12:.0f} of 12 |" in front
    every = got["all"]["arrival order"]["all"]
    assert f"{every['typical_miss']:.2f}x and {every['within_2x'] * 23:.0f} of 23" in front


def test_the_app_does_not_ship_it():
    assert not (STUDY.parents[1] / "src/gpuggs/slurm.py").exists()
