# When does sharing GPUs shorten the queue, and when does it backfire?

Sharing helps pools that spend much of their GPU time on one-GPU jobs. In pools that spend under 2% of it that way, it did almost nothing, and at 1.2x slower it made waiting a little longer in 29 of 44 periods. When shared jobs run 1.8x slower, sharing made waiting longer overall.

**This is exploratory.** A reviewer had run most of these replays on Helios before the plan was written, so the results were known in outline. The method is in [plan.md](plan.md).

The fixes come from "Plenty of Room in the Middle" (Sheinberg, Gupta, Plazonic, Halverson, Li, [arXiv 2610.36329](https://arxiv.org/abs/2610.36329)). It measured one Princeton cluster for 10 days and suggested better scheduling and sharing. It did not replay them. This study does, on different data, and is not connected to its authors.

## Each fix, next to more GPUs

100 periods of 28 days from 46 pools in the Helios logs, with 180,573 job-hours of waiting. Each row replays the same jobs with one thing changed.

| Fix | Total waiting | 95% range | Typical period | Periods made worse |
| --- | --- | --- | --- | --- |
| 10% more GPUs | 47% less | 34 to 58% | 57% less | 3 |
| 5% more GPUs | 32% less | 25 to 39% | 37% less | 5 |
| Share 75% of one-GPU jobs, no slowdown | 39% less | 22 to 51% | 12% less | 1 |
| Share 75%, 1.2x slower | 33% less | 16 to 45% | 4% less | 38 |
| Share 75%, 1.5x slower | 19% less | 3 to 30% | no change | 50 |
| Share 75%, 1.8x slower | 6% more | 32% more to 9% less | 3% more | 63 |
| Share 25%, 1.2x slower | 14% less | 6 to 20% | no change | 45 |
| Win back 5.5% of GPU time from idle jobs | 30% less | 22 to 37% | 31% less | 4 |
| Win back 2.8% of GPU time from idle jobs | 18% less | 13 to 23% | 17% less | 7 |
| Perfect time limits | 7% less | 0 to 13% | 2% less | 25 |
| Strict order instead of backfill | 69% more | 35 to 136% more | 30% more | 89 |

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

## Limits

- These periods were picked because the replay already comes within 2x of what happened, and because they were busy. The other 151 are not described here.
- Helios does not record GPU use. The idle jobs are random long jobs cut to 2 hours, and the shared jobs are random one-GPU jobs. Real idle or small jobs may be different.
- Sharing is optimistic. It ignores which halves sit on the same GPU, and whether both jobs fit in memory.
- Waiting is not everything. Shared jobs also run longer, so a shorter queue can still mean later results.
- Demand is held fixed. People may submit more once waits fall.
- Only 6 periods are above 30%, and at 1.5x and 1.8x their range covers almost anything.
- "Made worse" counts any increase. At 1.2x with 75% sharing, waiting rose by more than 1% in 28 of the 38, and by more than 5% in 17.
- Priorities, user limits and node placement are not modeled. One company, 2020.

## Repeat it

    python studies/which_fix/run.py

About 6 minutes on 8 cores, after the 36 MB Helios download (CC BY 4.0). Two runs gave the same numbers. Every period is in `results/windows.csv`. Ranges come from drawing whole pools again 2,000 times.
