# Does a Slurm-style order match a real cluster better?

Written on 29 December 2026, before any waiting time in this data was looked at. What had been looked at: the number of jobs, users and machines, GPUs per job, time limits, GPU-hours, and which machines each partition used from January to April.

## Data
CC-IN2P3 2024 ([Zenodo 18668107](https://zenodo.org/records/18668107), CC BY 4.0, described in [arXiv 2606.05914](https://arxiv.org/abs/2606.05914)). Only the `gpu` partition, and only jobs that started, ran and held GPUs. A wait runs from `eligible` to `start`. The time limit is the estimate.

**Settings from the paper:** age weight 1,500, fairshare weight 1,000, longest age 4 days, half-life 7 days, new scores every 5 minutes. The paper does not say which fairshare method was used, so both are run. Real shares are not known, so everyone who used the partition in 2024 gets the same share.

**Pool size** comes from the machines jobs ran on: 4 GPUs for each machine from the first day it runs a `gpu` job to the last. Expected: 56 GPUs before the middle of May and 64 after.

## Periods
The first 28 days only show who had used what. After that, the year is cut at each maintenance day (12 March, 25 June, 17 September, 3 December) and each change in pool size. Maintenance days are left out. Each stretch is cut into equal periods of about 14 days, at least 7. Every replay starts from the jobs that were really running and waiting. Jobs submitted in a period are scored, and only those.

## Replays
1. Arrival order with backfill, as in G-PUGGs today.
2. Slurm-style order, four ways: classic or Fair Tree, grouped by user or by account.

## Measures
How far off the average wait is in each period: the typical miss (median) and the share of periods within 2x. The same for one-GPU and multi-GPU jobs apart. Every version is reported.

## What counts as better
The version with the lowest typical miss in the first half of the periods is the one to test. On the second half it is better if its typical miss is lower than arrival order's **and** at least as many periods are within 2x. Otherwise it is not better.

If it is not better: write that down, stop, and leave the order out of the app. If it is better: run the sharing rule from `studies/which_fix` unchanged on the periods that match, then build it into the app.

## What could go wrong
- Accounts there are nested, and the real shares differ. One level with equal shares may be far from it.
- Some jobs may wait for a reason the data does not show: limits per user, a machine without enough free GPUs, or a maintenance day ahead that long jobs may not run into.
- Slurm reserves time for many waiting jobs. This replay does it for the first one.
- One cluster and about 20 periods. That is enough to see a large difference, not a small one.
