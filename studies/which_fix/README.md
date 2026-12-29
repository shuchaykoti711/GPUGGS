# When does sharing GPUs shorten the queue, and when does it backfire?

Sharing shortens the queue in pools that spend much of their GPU time on one-GPU jobs. But shared jobs run longer, and at 1.2x slower that took back most of the waiting it saved: over all periods 59,608 hours less waiting and 50,085 hours more running. In pools that spend under 2% of it that way, it did almost nothing, and at 1.2x slower it made waiting a little longer in 29 of 44 periods. When shared jobs run 1.8x slower, sharing made waiting longer overall.

**This is exploratory.** The plan was written after a first look at the same data, so the results were known in outline. The method is in [plan.md](plan.md).

The fixes come from "Plenty of Room in the Middle" (Sheinberg, Gupta, Plazonic, Halverson, Li, [arXiv 2610.36329](https://arxiv.org/abs/2610.36329)). It measured one Princeton cluster for 10 days and suggested better scheduling and sharing. It did not replay them. This study does, on different data, and is not connected to its authors.

## Each fix, next to more GPUs

100 periods of 28 days from 46 pools in the Helios logs, with 180,573 job-hours of waiting. Each row replays the same jobs with one thing changed.

| Fix | Total waiting | 95% range | Typical period | Periods made worse | Total time, waiting plus running |
| --- | --- | --- | --- | --- | --- |
| 10% more GPUs | 47% less | 34 to 58% | 57% less | 3 | 84,651 h sooner |
| 5% more GPUs | 32% less | 25 to 39% | 37% less | 5 | 57,616 h sooner |
| Share 75% of one-GPU jobs, no slowdown | 39% less | 22 to 51% | 12% less | 1 | 70,391 h sooner |
| Share 75%, 1.2x slower | 33% less | 16 to 45% | 4% less | 38 | 9,524 h sooner |
| Share 75%, 1.5x slower | 19% less | 3 to 30% | no change | 50 | 91,491 h later |
| Share 75%, 1.8x slower | 6% more | 32% more to 9% less | 3% more | 63 | 210,829 h later |
| Share 25%, 1.2x slower | 14% less | 6 to 20% | no change | 45 | 8,979 h sooner |
| Win back 5.5% of GPU time from idle jobs | 30% less | 22 to 37% | 31% less | 4 | 53,712 h sooner |
| Win back 2.8% of GPU time from idle jobs | 18% less | 13 to 23% | 17% less | 7 | 31,965 h sooner |
| Perfect time limits | 7% less | 0 to 13% | 2% less | 25 | 13,170 h sooner |
| Strict order instead of backfill | 69% more | 35 to 136% more | 30% more | 89 | 124,103 h later |

**Total time was added on 29 December 2026, and it changes the order.** The other columns are the numbers published before. Shared jobs run longer, and waiting alone hides that. Sharing 75% at 1.2x saves 59,608 hours of waiting and adds 50,085 hours of running, so jobs finish 9,524 hours sooner in all, and later overall in 76 of the 100 periods. By waiting it came right after 10% more GPUs. By total time it comes after perfect time limits. At 1.5x and 1.8x it makes jobs finish later overall. Stopping idle jobs early is not counted as finishing them sooner. The numbers are in `results/total.json`, from `total.py`.

Winning back idle GPU time does about as much as adding the same share of GPUs. In the Princeton paper, jobs that never used their GPUs held 2.82% of the reserved time.

Perfect time limits are not always better. In 25 periods they made waiting longer, because limits that are too long leave gaps that other jobs fill.

The 5% and 10% are rounded to whole GPUs, at least 1, so small pools grow by more than that.

## Sharing depends on the small jobs

75% of one-GPU jobs share, two to a GPU, and run 1.2x as long.

| One-GPU jobs' share of GPU time | Periods | Typical drop in waiting | 95% range | Made worse |
| --- | --- | --- | --- | --- |
| Under 2% | 44 | 0% | 2% more to 0% | 29 |
| 2 to 10% | 32 | 15% | 2 to 23% | 7 |
| 10 to 30% | 18 | 44% | 21 to 61% | 2 |
| Over 30% | 6 | 83% | 45 to 95% | 0 |

The rank correlation is 0.62, from 0.41 to 0.78. By cluster: Venus 0.56, Earth 0.64, Saturn 0.75, Uranus 0.33.

Part of this is expected: more small jobs means more to share. The useful part is where it stops helping, and that moves with the slowdown. This is the typical change with 75% sharing:

| Slowdown | Under 2% | 2 to 10% | 10 to 30% | Over 30% | Correlation |
| --- | --- | --- | --- | --- | --- |
| 1.0x | no change | 18% less | 50% less | 88% less | 0.82 |
| 1.2x | no change | 15% less | 44% less | 83% less | 0.62 |
| 1.5x | 2% more | 3% less | 32% less | 75% less | 0.43 |
| 1.8x | 6% more | 10% more | 6% less | 34% less | 0.23 |

So at 1.2x the line sits near 2% of GPU time. At 1.5x it is between 2 and 10%, and at 1.8x it is above 10%. With 25% or 50% of jobs sharing, the line is in about the same place and the changes are smaller. All settings are in `results/summary.json`.

## Smallest jobs first

Same 100 periods, against today's rule: order of arrival with backfill. Size is the expected run time x GPUs, with run times guessed from each user's earlier jobs. Jobs that need a quarter of the pool or more count as big.

| Rule | Total waiting | 95% range | Typical period | Made worse | Big jobs wait | Longest wait |
| --- | --- | --- | --- | --- | --- | --- |
| Smallest first, 24 h limit | 14% less | 0 to 26% | 7% less | 28 | 90% more | 180 h |
| Smallest first, no limit | 19% less | 8 to 29% | 10% less | 24 | 107% more | 481 h |
| Shortest first, 24 h limit | 10% less | 6% more to 22% less | 3% less | 32 | 77% more | 180 h |
| Only reorder the backfill, smallest first | 2% less | 1 to 3% | no change | 20 | no change | 157 h |
| Smallest first, 24 h limit, true run times | 37% less | 29 to 44% | 28% less | 9 | 20% more | 157 h |

**Big jobs pay for it.** Waiting falls overall because many small jobs start sooner, and the biggest ones wait almost twice as long. The range for big jobs with the 24 hour limit is 38 to 152% more. Today the longest wait is 157 hours.

The 24 hour limit cuts the longest wait from 481 hours to 180, but it does not promise a start after 24 hours. A job past the limit goes first in line, and still needs enough free GPUs.

The last row is a ceiling, since nobody knows true run times beforehand. True run times alone, in order of arrival, give 7% less (Perfect time limits, above). So better guesses and a better order are worth more together than apart.

### Does a simpler guess change this?

Smallest first with the 24 hour limit, on the same 100 periods, with each guess used for the order and the backfill. Every guess uses only jobs that had already finished.

| Guess of the run time | Total waiting | 95% range | Typical period | Made worse |
| --- | --- | --- | --- | --- |
| Longest of the user's last 5 jobs with the same GPU count (used above) | 14% less | 0 to 26% | 7% less | 28 |
| Average of the last 2, same GPU count | 14% less | 5 to 22% | 6% less | 31 |
| Median of the last 5, same GPU count | 13% less | 1 to 22% | 7% less | 33 |
| Average of the last 2, any GPU count | 12% less | 2% more to 23% less | 4% less | 32 |
| Longest of the last 5, any GPU count | 13% more | 81% more to 20% less | 6% less | 29 |

Not much, as long as the guess looks at jobs of the same size. Ignoring the size can backfire badly in a few periods, so the app keeps matching it.

### Where the rule comes from

Carastan-Santos et al., CCGrid 2019 ([HAL](https://hal.science/hal-02237895)). They replayed logs from five other clusters and found that smallest area first with backfilling did better than order of arrival with backfilling. They also use a waiting limit, so that no job starves. Only the abstract and search summaries were read here, because the full text could not be opened, so nothing here is checked against their numbers.

## Limits

- These periods were picked because the replay already comes within 2x of what happened, and because they were busy. The other 151 are not described here.
- Helios does not record GPU use. The idle jobs are random long jobs cut to 2 hours, and the shared jobs are random one-GPU jobs. Real idle or small jobs may be different.
- Sharing is optimistic. It ignores which halves sit on the same GPU, and whether both jobs fit in memory.
- Shared jobs also run longer, so a shorter queue can still mean later results. See the total time column.
- Demand is held fixed. People may submit more once waits fall.
- Only 6 periods are above 30%, and at 1.5x and 1.8x their range covers almost anything.
- "Made worse" counts any increase. At 1.2x with 75% sharing, waiting rose by more than 1% in 28 of the 38, and by more than 5% in 17.
- Priorities, user limits and node placement are not modeled. One company, 2020.
- With smallest jobs first, people could split jobs or ask for less time to move up. That is not modeled.

## Repeat it

    python studies/which_fix/run.py

    python studies/which_fix/orders.py

    python studies/which_fix/guesses.py

    python studies/which_fix/total.py

The second is for smallest jobs first, and takes about half a minute. The third tries other run time guesses, in about a minute. The fourth adds the total time column, in under a minute. The first takes about 6 minutes on 8 cores, after the 36 MB Helios download (CC BY 4.0). Two runs gave the same numbers. Every period is in `results/windows.csv`. Ranges come from drawing whole pools again 2,000 times.
