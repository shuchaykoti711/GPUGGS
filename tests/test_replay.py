import json
from pathlib import Path

import pytest

from gpuggs.bridge import SYNTHETIC, Session, dump, view
from gpuggs.replay import replay
from gpuggs.scenario import DEFAULT, parse
from gpuggs.study import Study

WEB = Path(__file__).parents[1] / "web"
EXAMPLES = sorted((WEB / "src/generated/examples").glob("*.json"))


def study(**work):
    return Study(parse(DEFAULT | {"workload": DEFAULT["workload"] | work}))


def busy(jobs, t):
    return sum(g for _, _, _, start, end, g, cloud in jobs
               if not cloud and start is not None and start <= t and (end is None or t < end))


@pytest.mark.parametrize("load", [.7, 1.2])
def test_a_replay_never_uses_more_gpus_than_the_pool_has(load):
    got = replay(study(load=load), ["Keep current pool", "Buy 2 GPUs", "Rent after 4 h"])
    assert [p["gpus"] for p in got["pools"]] == [8, 10, 8] and got["crowded"] == (load > 1)
    for pool in got["pools"]:
        assert pool["jobs"] and max(busy(pool["jobs"], h) for h in range(168)) <= pool["gpus"]


def test_both_sides_get_the_same_jobs():
    now, then = replay(study(), ["Keep current pool", "Buy 1 GPU"])["pools"]
    arrived = lambda p: {(n, submit, gpus) for n, submit, _, _, _, gpus, _ in p["jobs"] if submit >= 0}
    assert arrived(now) == arrived(then) and arrived(now)


def test_the_week_matches_the_full_simulation():
    s = study()
    full = s.play(("keep",), s._jobs(("keep",), 1, 0))
    jobs = replay(s, ["Keep current pool"])["pools"][0]["jobs"]
    first = next(row for row in jobs if row[3] is not None and row[3] >= 0)
    begin = full.starts[first[0]] - first[3] * 3600
    for n, _, _, start, _, _, _ in jobs:
        if start is None:
            assert full.starts[n] >= begin + 168 * 3600 - 1
        else:
            assert full.starts[n] == pytest.approx(begin + start * 3600, abs=1)


def test_jobs_leave_the_line_before_they_start_in_the_cloud():
    jobs = replay(study(), ["Rent after 4 h"])["pools"][0]["jobs"]
    sent = [j for j in jobs if j[6] and j[3] is not None]
    assert sent and all(start - left == pytest.approx(1 / 6, abs=1e-3) and left - submit == pytest.approx(4, abs=1e-3)
                        for _, submit, left, start, *_ in sent)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_shipped_examples_match_the_engine(path):
    """Examples made from a job log ship that log next to their results."""
    shipped, log = json.loads(path.read_text()), path.with_suffix(".csv")
    assert log.exists() == (shipped["scenario"]["workload"]["kind"] == "import")

    def opened():
        session = Session()
        if log.exists():
            assert json.loads(session.read_log(log.read_text()))["error"] is None
        assert json.loads(session.set_scenario(json.dumps(shipped["scenario"])))["error"] is None
        return session

    s = opened().study
    rows = {(json.dumps(p), m, r): x for p, m, r, x in shipped["results"][0]}
    for physics, demand in s._cells(None):
        s.outcome(physics, demand, 0)
    assert all(rows[json.dumps(p), m, r] == x for p, m, r, x in dump(s))
    session = opened()
    session.merge(json.dumps(shipped["results"]))
    again = view(session.study, session.checked if log.exists() else SYNTHETIC)
    assert {**again, "simulations": 0} == {**shipped["view"], "simulations": 0} and again["settled"]


def test_every_example_ships():
    assert [p.stem for p in EXAMPLES] == sorted(x["id"] for x in json.loads((WEB / "examples.json").read_text()))


def test_the_sample_log_earns_full_support():
    s = Session()
    assert json.loads(s.read_log((WEB / "public/sample-jobs.csv").read_text()))["error"] is None
    s.set_scenario(json.dumps(DEFAULT | {"workload": {"kind": "import"}}))
    assert json.loads(s.view())["advice"] == "full"
