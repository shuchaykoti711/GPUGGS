# Which fix shortens the queue most?

Written on 28 December 2026, before the full run.

**This is exploratory.** Most of these replays had been run on Helios before this plan was written, so the numbers were known. What is new is more draws, more settings, and ranges.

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

# Smallest jobs first

Added on 29 December 2026, before this part was run here.

**This is exploratory too.** It had already been tried on the same 100 windows, and those numbers were known before this plan was written. They are used as check values. The idea comes from Carastan-Santos et al., CCGrid 2019 (hal.science/hal-02237895), who tested it on other clusters.

## Question
How much waiting would a different job order remove, and who would wait longer for it?

## Rules
Size is the expected run time x GPUs. Expected run times are guessed from each user's earlier jobs, as above. The first job in line gets a reservation, and the rest may start if they do not delay it, tried in the same order.

- **Smallest first, 24 hour limit.** Smallest size first. A job that has waited over 24 hours goes ahead of all others, oldest first.
- **Smallest first, no limit.**
- **Shortest first, 24 hour limit.** The same with expected run time alone.
- **Only reorder the backfill.** The oldest job keeps its reservation. The others are tried smallest first.
- **Smallest first, 24 hour limit, true run times.** For the order and for the backfill. A ceiling that nobody reaches.

The order is looked at again whenever a job arrives or ends.

## Measures
The same as above, on the same 100 windows: total waiting, the median change per window, windows made worse, and ranges from drawing whole pools again. Also, for jobs that ask for a quarter of the pool or more, the change in their total waiting, and the longest wait of any job.

## What could go wrong
- Big jobs pay for this, so their waiting is always shown next to the average.
- People could split jobs or ask for less time to move up.
- Every window starts from the recorded state, with jobs already in line.

# Simpler run time guesses

Added on 29 December 2026, before this part was run here.

**Exploratory.** An earlier try on the same windows gave 12 to 16% less waiting. Its exact rules were not written down, so these are mine, and the range is only a rough check.

## Question
Smallest jobs first needs a guess of each run time. Does another simple guess change how much it helps?

## Guesses
All use only jobs that had finished before the new one was submitted, and one day when there are none.

- **Longest of the last 5**, from jobs with the same number of GPUs when there are any. This is what the app uses.
- **Longest of the last 5, any number of GPUs.**
- **Median of the last 5**, same number of GPUs first.
- **Average of the last 2**, same number of GPUs first.
- **Average of the last 2, any number of GPUs.**

Each is used for the order and for the backfill, with the 24 hour limit, on the same 100 windows. The comparison is today's order with the app's guess, as above. Measures are the same as for smallest jobs first.
