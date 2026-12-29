# Which fix shortens the queue most?

Written on 28 December 2026, before the full run.

**This is exploratory.** A reviewer already ran most of these replays on Helios, and a trial run here repeated them. The numbers were known before this plan. What is new is more draws, more settings, and ranges.

## Questions
1. How much waiting would each fix remove, next to 5% and 10% more GPUs?
2. When does sharing GPUs shorten the queue, and when does it backfire? The idea: the more GPU time a pool spends on one-GPU jobs, the more sharing helps.

## Windows
The 251 windows of `studies/helios`, kept when the backfill replay with estimated run times has a mean wait within 2x of the recorded one, and at least 100 job-hours of waiting in the replay. That should leave 100. They are picked because the replay works on them, so results say nothing about the others.

## Replays
All use backfill with run times estimated from each user's earlier jobs, from the recorded state at the start of the window. Only jobs submitted in the window are changed or counted.

- **Stop idle jobs.** Take jobs over 2 hours in random order and cut them to 2 hours. Skip one that would go past the target. Targets: 3% and 6% of the GPU time in the window. 20 draws. Helios does not record use, so these jobs are random, not known to be idle.
- **Share GPUs.** Double the pool and every job's GPU count. A random 25%, 50% or 75% of one-GPU jobs then take one half and run 1.0, 1.2, 1.5 or 1.8 times as long, estimate included. 5 draws.
- **Better time limits.** The same replay with true run times. No prediction could do better.
- **More GPUs.** 5% and 10%, rounded, at least 1.
- **Strict order** instead of backfill, for comparison.

## Measures
Total waiting over all windows, the median change per window, and how many windows got worse. For several draws, the mean of the draws. For sharing: windows grouped by the share of GPU time used by one-GPU jobs (under 2%, 2 to 10%, 10 to 30%, over 30%), and the rank correlation between that share and the drop in waiting.

Ranges come from drawing whole pools again, since windows from one pool are related. Every setting is reported, whatever it shows.

## What could go wrong
- More small jobs means more to share, so part of question 2 is expected. The useful part is where sharing starts to backfire.
- Sharing is optimistic: it ignores which halves sit on the same GPU, and memory.
- Demand is held fixed. Shorter waits may bring more jobs.
