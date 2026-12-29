# What does one job cost everyone else?

When a big job runs on a full pool, everyone behind it waits longer. Most big jobs cost others almost nothing. In a typical busy period, though, one job accounted for 31% of all the waiting.

**This is exploratory.** It had been tried on the same data before the plan was written, so the results were known in outline. The method is in [plan.md](plan.md). Economists call this cost an externality (Naor, "The Regulation of Queue Size by Levying Tolls", 1969).

## What was done

The 100 busy periods of 28 days from [which_fix](../which_fix/README.md), in order of arrival with backfill, with run times estimated from each user's earlier jobs. In each period, the 8 jobs that used the most GPU time were taken out one at a time, and the period was replayed. A job's cost is how much less the others waited without it. Its own wait does not count.

## Results

| Measure, over 800 jobs | Result | 95% range |
| --- | --- | --- |
| Jobs that cost others almost nothing, under 0.05 hours per GPU-hour used | 63% | 53 to 72% |
| Typical cost, hours of waiting per GPU-hour used | 0.02 | 0.01 to 0.04 |
| 90th percentile | 0.29 | 0.18 to 0.52 |
| Costliest job's share of all waiting, typical period | 31% | 29 to 36% |

So size alone does not say what a job costs. What matters is whether others were in line behind it.

A costly job may still have been worth it. The point is when it ran.

## Limits

- The numbers do not add up across jobs. Two jobs can each be the reason for the same wait.
- People would have acted differently if the job had not been there.
- Only the 8 largest jobs of each period were tried. A smaller one may cost more.
- For 9 of the 800 jobs, the others waited longer without it, because the rest fell into a worse order.
- These periods were picked because they were busy and the replay comes within 2x of what happened. Quiet pools would show less.
- Priorities, user limits and node placement are not modeled. One company, 2020.

## Repeat it

    python studies/job_cost/run.py

About half a minute on 8 cores, after the 36 MB Helios download (CC BY 4.0). Every job is in `results/jobs.csv`, by period, with no user. Ranges come from drawing whole pools again 2,000 times.
