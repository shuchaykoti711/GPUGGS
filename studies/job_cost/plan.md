# What does one job cost everyone else?

Written on 29 December 2026, before the run here.

**This is exploratory.** It had already been tried on the same windows, and those numbers were known. They are used as check values.

## Question
When a big job runs on a full pool, everyone behind it waits longer. How much waiting does one job add for others, and is it a few jobs or many? Economists call this an externality (Naor, 1969, on queues and tolls).

## Method
- The 100 windows of `studies/which_fix`. Arrival order with backfill, run times estimated from each user's earlier jobs.
- In each window, the 8 jobs submitted in it that use the most GPU time (GPUs x run time).
- Replay the window without that one job. Its cost is the waiting of all other jobs with it, minus their waiting without it. Its own wait does not count.
- Nothing else changes. The other jobs arrive when they did.

## Measures
- Hours of waiting added per GPU-hour the job used: the median, the 90th percentile, and the share under 0.05.
- In each window, the costliest of the 8 as a share of all waiting in the window. The median over windows.

Ranges come from drawing whole pools again.

## What could go wrong
- The numbers do not add up across jobs. Two jobs can each be the reason for the same wait.
- People would have acted differently without the job.
- Only the largest jobs are tried, so a smaller one may cost more.
- A cost can be below zero, when removing a job happens to reorder the rest badly.
