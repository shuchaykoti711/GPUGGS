"""One week of a pool, job by job, for people to watch.

The jobs and the scheduling are the ones the results are made from: replicate 0 at today's demand.
"""
from __future__ import annotations

from .demand import WEEK
from .study import BEGIN, HORIZON, HOUR, Study

WEEKS = int((HORIZON - BEGIN) // WEEK)


def usual_week(study: Study) -> float:
    """Start of the scored week whose average wait is closest to the average of all of them."""
    result = study.play(("keep",), study._jobs(("keep",), 1, 0))
    waits: list[list[float]] = [[] for _ in range(WEEKS)]
    for job, wait in zip(result.jobs, result.waits):
        week = int((job.submit - BEGIN) // WEEK)
        if 0 <= week < WEEKS:
            waits[week].append(wait)
    means = {i: sum(w) / len(w) for i, w in enumerate(waits) if w}
    if not means:
        return BEGIN
    usual = sum(means.values()) / len(means)
    return BEGIN + WEEK * min(means, key=lambda i: abs(means[i] - usual))


def replay(study: Study, ids: list[str]) -> dict:
    """The same week of jobs under each option.

    A job is [number, submitted, left the queue, started, ended, GPUs, in cloud], in hours from the start of the
    week. Moments after the week are null: they would depend on jobs that are left out. A pool that cannot keep
    up has no usual week, so it is shown from empty.
    """
    crowded = study.hopeless(("keep",), 1)
    begin = 0 if crowded else usual_week(study)
    end = begin + WEEK
    pools = []
    for option in (o for o in study.scenario.options if o.label in ids):
        jobs = [j for j in study._jobs(option.physics, 1, 0) if j.submit < end]
        result = study.play(option.physics, jobs)
        at = lambda t: None if t >= end else round((t - begin) / HOUR, 4)
        rows = []
        for i, (job, start, cloud) in enumerate(zip(jobs, result.starts, result.cloud)):
            if start + job.runtime > begin:
                left = start - study.scenario.cloud.provision if cloud else start
                rows.append([i, at(job.submit), at(left), at(start), at(start + job.runtime), job.gpus, int(cloud)])
        pools.append({"id": option.label, "gpus": result.gpus, "jobs": rows})
    return {"hours": WEEK / HOUR, "crowded": crowded, "pools": pools}
