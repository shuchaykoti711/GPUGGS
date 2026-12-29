"""Add a scheduling rule: the waiting job that asks for the fewest GPUs goes first.

    python examples/new_rule.py

A rule is one entry in POLICIES and one in RANKS. Whenever GPUs come free, the engine starts every waiting job that fits,
lowest rank first. Ties go to the job that arrived first. Mark a rule "hindsight" if its rank reads job.runtime,
because no real scheduler knows that. For a real rule, use job.estimate.
"""
from gpuggs import POLICIES, RANKS, Policy, Workload, generate, simulate, summarize

POLICIES["smallest"] = Policy("smallest", "submission", "Fewest GPUs first, among jobs that fit. Can starve large jobs.")
RANKS["smallest"] = lambda job: job.gpus

if __name__ == "__main__":
    jobs = generate(Workload(), seed=1)
    for name in ("fcfs", "easy", "smallest"):
        print(f"{name:9} {summarize(simulate(jobs, 8, name)).mean_wait / 3600:6.2f} h average wait")
