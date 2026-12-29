# How well does the replay match a second cluster, and does a Slurm-style order help?

**Arrival order with backfill, which G-PUGGs uses, had a typical miss of 1.31x and was within 2x in 10 of 12 periods.** That is on CC-IN2P3, a cluster it had not been tried on. Twelve periods is a small sample.

**A Slurm-style order did not pass the rule set beforehand.** On the later periods the best Slurm-style version had a lower typical miss, 1.21x against 1.31x, but fewer periods within 2x, 8 of 12 against 10 of 12. Its code is in this folder only. It is not in the app.

The [plan](plan.md) was committed before any waiting time was looked at. Repeat it with `python studies/slurm_order/run.py`. The first run downloads 885 MB.

## Data
CC-IN2P3 2024, the `gpu` partition: 34,486 jobs that ran, 152 users, 37 accounts. The data is by Guillaume Cochard and Bertrand Simon: "CC-IN2P3 2024 Workload Dataset" ([Zenodo 18668107](https://zenodo.org/records/18668107), CC BY 4.0), described in "IN2P3 Computing Center 2024 Workload Dataset" ([arXiv 2606.05914](https://arxiv.org/abs/2606.05914)). They did not make, review or endorse this study. The raw data is not in this repository. What is here is how far off each period was. It was cut into 23 periods of about 14 days.

The pool had 56 GPUs until 10 May, 60 until 15 October, and 64 after. The plan expected 64 from the middle of May. The most GPUs in use at once agrees with 56, 60 and 64.

## Later half, the test
Fair Tree by user had the lowest typical miss of the four in the first half, so it is the one tested here.

| Order | Typical miss | Within 2x |
| --- | --- | --- |
| Arrival order with backfill | 1.31x | 10 of 12 (83%) |
| Classic, by user | 1.33x | 7 of 12 (58%) |
| Classic, by account | 1.30x | 8 of 12 (67%) |
| Fair Tree, by user | 1.21x | 8 of 12 (67%) |
| Fair Tree, by account | 1.28x | 9 of 12 (75%) |

## First half
| Order | Typical miss | Within 2x |
| --- | --- | --- |
| Arrival order with backfill | 1.48x | 7 of 11 (64%) |
| Classic, by user | 1.92x | 6 of 11 (55%) |
| Classic, by account | 1.90x | 7 of 11 (64%) |
| Fair Tree, by user | 1.58x | 7 of 11 (64%) |
| Fair Tree, by account | 1.66x | 8 of 11 (73%) |

## All periods
| Order | Typical miss | Within 2x |
| --- | --- | --- |
| Arrival order with backfill | 1.33x | 17 of 23 (74%) |
| Classic, by user | 1.83x | 13 of 23 (57%) |
| Classic, by account | 1.79x | 15 of 23 (65%) |
| Fair Tree, by user | 1.35x | 15 of 23 (65%) |
| Fair Tree, by account | 1.47x | 17 of 23 (74%) |

One-GPU and multi-GPU jobs apart, all periods:

| Order | One-GPU: typical miss | Within 2x | Multi-GPU: typical miss | Within 2x |
| --- | --- | --- | --- | --- |
| Arrival order with backfill | 1.30x | 17 of 23 | 2.20x | 8 of 23 |
| Classic, by user | 1.76x | 16 of 23 | 4.65x | 6 of 23 |
| Classic, by account | 1.66x | 16 of 23 | 3.86x | 7 of 23 |
| Fair Tree, by user | 1.34x | 18 of 23 | 2.63x | 9 of 23 |
| Fair Tree, by account | 1.45x | 18 of 23 | 2.62x | 7 of 23 |

Jobs that need several GPUs are matched badly by every order.

## How this order differs from real Slurm
1. Slurm reserves time for many waiting jobs. This replay does it for the first one only.
2. Slurm normally counts CPU time as use, unless a site sets other weights. This counts GPU time.
3. Slurm places accounts in a tree with a share for each. The real shares are not public, so everyone here is on one level with an equal share. In Fair Tree, users who tie share the better rank.

The weights for age and fairshare, the longest age and the half-life are the ones in the paper.

## What this does not settle
- The paper does not say which fairshare method was used.
- Limits per user, and long jobs held back before a maintenance day, are not in the data. Some short waits were missed by every version, up to 19x in the period from 11 April, where nobody waited in any replay.
- One cluster and 12 test periods cannot show a small difference.

**Sharing.** The sharing rule from `studies/which_fix` was not tested on this data. The plan ran it only if the new order was better, and it was not.
