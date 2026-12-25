"""Builds realistic log files from a simulated pool, so imports can be checked end to end."""
from datetime import datetime, timezone

from gpuggs import Workload, generate, simulate

HEADER = "JobIDRaw|User|Partition|Submit|Eligible|Start|End|ElapsedRaw|Timelimit|State|AllocTRES"
T0 = 1_767_225_600   # 2026-01-01 00:00


def clock(seconds):
    return datetime.fromtimestamp(T0 + seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def limit(seconds):
    d, rest = divmod(int(seconds), 86400)
    return (f"{d}-" if d else "") + f"{rest // 3600:02}:{rest // 60 % 60:02}:{rest % 60:02}"


def history(days=120, seed=3, gpus=8, policy="easy", load=.7):
    jobs = generate(Workload(gpus=gpus, load=load, days=days), seed)
    return jobs, simulate(jobs, gpus, policy).starts


def slurm(jobs, starts, partition="gpu"):
    return "\n".join([HEADER, *(
        f"{i}|{j.user}|{partition}|{clock(j.submit)}|{clock(j.submit)}|{clock(s)}|{clock(s + j.runtime)}|{j.runtime}"
        f"|{limit(j.estimate)}|COMPLETED|billing=8,cpu=8,gres/gpu:a100={j.gpus},gres/gpu={j.gpus},mem=64G,node=1"
        for i, (j, s) in enumerate(zip(jobs, starts)))]) + "\n"


def csv_text(jobs, starts, columns=("job_id", "submit", "start", "runtime_s", "gpus", "user", "estimate_s")):
    rows = [dict(job_id=i, submit=T0 + j.submit, start=T0 + s, runtime_s=j.runtime, gpus=j.gpus, user=j.user, estimate_s=j.estimate)
            for i, (j, s) in enumerate(zip(jobs, starts))]
    return "\n".join([",".join(columns), *(",".join(str(r[c]) for c in columns) for r in rows)]) + "\n"
