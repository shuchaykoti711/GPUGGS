# Mathematics

## Queue
Offered load = sum(gpus x runtime) / (pool GPUs x period). Below 1 the queue settles, but close to 1 it does so slowly and the waits are very long. The app never recommends an option at .95 or above unless the user changes that cutoff, a chosen safety margin. At 1 or above the queue never settles and averages depend on how long you simulate.

Theory checks for the engine are in `src/gpuggs/theory.py` and `tests/test_theory.py`.

## Ownership cost
    NPC = K - R / (1 + r)^T + sum over t = 1..T of O / (1 + r)^(t - 1/2)
    monthly rate q = (1 + r)^(1/12) - 1
    monthly cost = NPC x q / (1 - (1 + q)^(-12 T))

K purchase price, R resale value, O yearly operating cost, r yearly discount rate, T whole years. When r = 0, monthly cost = NPC / (12 T). Do not also subtract depreciation.

One-off engineering cost uses the same monthly conversion with NPC = hours x wage + other one-off costs.

**Check values**
| Input | Monthly cost |
| --- | --- |
| K 24,400, resale 20%, O 2,600, r 10%, T 3 | $882.27 |
| K 3,600, resale 0, O 1,200, r 0, T 3 | $200.00 |
| Engineering 80 h x $100, r 10%, T 3 | $256.52 |

## Rent by the hour or commit
    monthly cost = GPUs x committed price x 730
    worth it above = committed price / hourly price

Check: $2.00 against $2.89 is 69.2% of the time. One GPU at $2.00 costs $1,460 a month and $17,520 over 12 months. In the simulation the GPUs join the pool, as bought ones do.

## Measured speedup
Only a measured speedup can be the answer. A typed one is a guess, priced and listed after it.

    speedup = sum(run times before) / sum(run times after), rounded down to 2 decimals

Totals, not an average of ratios, so long jobs count for more, as they do on the GPUs. Under 1.01 is refused.

**Check value:** 10 h to 6 h and 2 h to 2 h gives 12 / 8 = 1.5x.

## Turnaround and net benefit
Turnaround = wait + runtime. tau is mean turnaround in hours, N is jobs per month.

    NB(v) = v x (tau_0 - tau_x) x (N_0 + N_x) / 2 - added monthly cash cost

Subscript 0 is the current pool at the same external demand and x is the option. v is dollars per job-hour of earlier results. With no induced demand, N_0 = N_x and this is v x turnaround hours saved - cost.

Extra jobs get half the time saved. This is the "rule of a half" from transport appraisal. Whether it fits GPU work is unproven, so induced demand is off by default and labeled experimental.

**Check value:** v 2, tau_0 10, tau_x 6, N_0 100, N_x 120, cost 500 gives 2 x 4 x 110 - 500 = 380.

## Induced demand
    N_x = N_0 x (tau_x / tau_0)^(-e)

tau_x depends on N_x, so solve by bisection on the demand multiplier between 1 and the largest multiplier generated. Cap and flag if the answer hits that limit. Turnaround can never end up above tau_0.

## Break-even price
Net benefit is a straight line in the GPU price, the cloud price and v. For two options with net benefit a1 + b1 p and a2 + b2 p, they tie at p = (a1 - a2) / (b2 - b1). The break-even is the nearest tie on each side of today's value. Demand is different: waits do not follow a straight line, so only the two simulated levels on either side of a change are named.

## Regret
For each scenario, regret of an option = best option's net benefit - its own. Rank options by their largest regret across scenarios. No scenario probabilities are needed.

**Check value**
| Option | Low | Medium | High | Largest regret |
| --- | --- | --- | --- | --- |
| Buy | -400 | 800 | 3,000 | 900 |
| Rent | 300 | 1,000 | 2,400 | **600** |
| Optimize | 500 | 1,300 | 1,800 | 1,200 |

## Quick ownership rule
With no waiting allowed and instant cloud, own the n-th GPU only if P(demand >= n GPUs) > owned hourly cost / cloud hourly price. Use it as a sanity check in tests, not in the UI.

## AI model comparison
Per task and model: value V, cost C, energy E, machine-hours H, success rate s.

    V = s x expert hours x wage x value setting        (published rows give V directly)
    C = given cost, or machine price x time, + electricity price x E / 3.6 on your own machine
    net = V - C - review - (1 - s) x cost of a missed failure        (published rows skip the last term)

    maximize sum(x net)  with  sum(x) <= tasks, sum(x E) <= energy, sum(x C) <= budget, sum(x H) <= hours, x >= 0

The best mix is at a corner: k models used with k limits met exactly. It is found with exact fractions, so nothing depends on a tolerance. Whole tasks use branch and bound on the same solver, at most 200 steps, and report the gap to the upper bound.

**Value of a little more** of a limit is the change in net value per unit when it rises by one part in a billion. **Actual gain** solves again in whole tasks at the higher limit.

**Switching point.** At the best corner, the amounts, the limits left over, the worth of each limit and the shortfall of each unused model, all times the determinant, are polynomials of degree 2 or less in any one input. The nearest root ahead is where that corner stops being best. If the same models still get tasks past it, the search goes on from there.

**Success rate range**, for fewer than 100 tasks, is the 90% Wilson interval with z 1.6449.

**Check values**, from Table 23 of arXiv 2610.30858v2:

| Case | Result |
| --- | --- |
| 1,000 tasks, 200 MJ | 309.3 GLM and 690.7 Gemma, $50,341 a day |
| The same in whole tasks | 309 and 691, 199.897 MJ, $50,330.75 |
| One more MJ at 200 MJ | $95.35 at the margin, $95.25 in whole tasks |
| net 7, 5.5; energy 6, 5; 1,000 tasks, 10 MJ | two of the second, $11.00 |
| net 11, 5.49, 10.5; use 1, 1, 1 and 20000001, 10000000, 20000000; limits 2 and 20000000 | two of the second, $10.98 |

## Which model should you run
Model j got k of n prompts right, so its rate is p = k / n. A plan x gives x_j whole tasks to each model.

- **Plan:** maximize the sum of p_j x_j. The tasks add up to at most the number to do, and seconds, dollars and energy (watts x seconds) stay within the limits that are set. Solved by `whole_tasks`. Equal plans go to the model with the higher score, then the faster, then the cheaper.
- **Likely range:** 90% Wilson range for each p.
- **Know enough:** the plan is best at every combination of low, measured and high rates. Only the low and high ends need solving. For a fixed plan, the shortfall against the best plan is the largest of several straight lines in the rates, so it peaks at an end. A tested search over all three levels gives the same number.
- **Rounding:** at another rate the solver may move a few tasks to use the last seconds. That counts as the same plan when it moves under 1% of the tasks and is worth less than one correct answer.
- **Risk:** the largest shortfall over those combinations.
- **More prompts:** keep each p, raise n by 8 at a time, and take the first size where the plan holds. Ranges only narrow as n grows, so the search can halve the gap. Past 2,000 more prompts on each model, or more prompts than there are tasks, testing is not worth it. The page then gives the plan with the smallest risk among the measured plan and the plans that are best at some combination.
- **Gap between two models:** with rates p > q and ranges (l1, u1), (l2, u2), the Newcombe range is p - q - sqrt((p - l1)^2 + (u2 - q)^2) to p - q + sqrt((u1 - p)^2 + (q - l2)^2). Clear when it leaves out zero.
- **Same prompts on both:** of the prompts where the two differ, w went to one model and l to the other. The exact two-sided sign test gives p = 2 P(X <= min(w, l)) with X ~ Binomial(w + l, 1/2), at most 1. Clear below 0.10.

Hand-checked, with Big 21/24 at 40 s, Small 18/24 at 12 s and 8 hours:

| Check | Value |
| --- | --- |
| Ranges | 72.5% to 94.9%, and 58.5% to 86.5% |
| Gap | +12.5 points, from -6.4 to +30.6. Too close to call |
| 3,000 tasks | 0 and 2,400. 1,800 right. Risk 0 |
| 1,000 tasks | 600 and 400. 825 right. Risk 83.8 |
| 500 tasks | 500 and 0. 437.5 right. Risk 69.9 |
| To settle 1,000 or 500 tasks | 112 prompts each in total, 88 more |
| 12/12 against 11/12 | +8.3 points, from -11.2 to +30.1 |
| 210/240 against 180/240 | +12.5 points, from +6.7 to +18.3. Clear |
| 5 won and 2 lost, 10 won and 2 lost | p = 0.453, p = 0.039 |
| 160/200 at $0.002, 180/200 at $0.02, 10,000 tasks, $50 | 8,334 and 1,666. Risk 0 |

These are ranges, not probabilities. Two models at opposite ends of their ranges at once is unlikely, so the check is cautious.

**Cost per right answer.**

    cost of a task    = price per prompt, or watts x seconds / 3,600,000 x price per kWh
    per 1,000 right   = 1000 x cost of a task / score
    each extra right  = (cost A - cost B) / (score A - score B), and the same for seconds

| Check | Per 1,000 right | Each extra right answer |
| --- | --- | --- |
| API, 80% at $0.002 and 90% at $0.02 | $2.50 and $22.22 | $0.18 |
| Local, 300 W, $0.17 per kWh, 21/24 at 40 s and 18/24 at 12 s | $0.648 and $0.227 | $0.0032 and 224 s, too close to call |

## Why jobs waited
Only recorded times are used. At time t the free GPUs are the pool size at t less the GPUs of every job then running. For a job that asked for g GPUs and waited more than 60 seconds, its wait is split at every moment the free count changes:

    short = time with free < g
    free  = time with free >= g
    share with enough free = sum of free / sum of all waits

Example: 4 GPUs. A runs from hour 1 to 10 on 3. B wants 2 at hour 1 and starts at hour 11. Only 1 is free until hour 10, then 4. So 9 hours short, 1 hour free, and for 10% of the waiting enough GPUs were free.

Two waiting jobs can count the same free GPUs, so this is a share of waiting, not of GPU time. When at least 20 jobs needed a quarter of the pool, the page compares how often that much was free with how many of them started within a minute. If they start at once far more often than there was room, people may be waiting before they submit.

## Which fix
Each period is replayed with the jobs and arrival times as recorded, then again with one thing changed. The first 28 days only fill the queue and train the time estimates when there is enough log.

    cut   = 1 - waiting with the fix / waiting without it
    gain  = (waiting before - waiting after - running added) / waiting before

Fixes are ranked by gain. Only sharing adds running. A stopped idle job runs shorter, and that is not counted as a gain.

| Check | Waiting saved | Running added | Total |
| --- | --- | --- | --- |
| `tests/logs/clean.txt`, 32 GPUs, half share, 1.2x | 296 h | 190 h | 106 h sooner |
| The same at 1.5x and 1.8x | 296 h | 475 h, 759 h | 179 h and 463 h later |
| Blocked line example, 16 GPUs, strict order, 1.2x | 353 h | 767 h | 414 h later |

- Idle jobs: jobs over 2 hours are cut to 2 hours, in random order, until a share of the GPU time is won back: 1% and 6%, two guesses. With GPU use, exactly the jobs at 0% are cut.
- Sharing: 10% and 75% of the one-GPU jobs, two guesses, count as half a GPU and run 1.2x as long. With GPU use, half of them, and only jobs under 20% of compute and memory.
- How much sharing slows jobs is a guess. Sharing is replayed at 1.2x, 1.5x and 1.7x with the same random draws, and the range from worst to best is shown. Only 1.2x ranks. On `tests/logs/clean.txt`, half share, that is 368 h later to 106 h sooner. A number that someone gives is the only one used.
- Whether the answer holds up: with gain g of the fix it names, and best gain b of it and every fix that could be the answer, it holds when g > 0 and g >= 90% of b at every guess replayed. If the answer is more GPUs, it changes as soon as a fix without new GPUs has 90% of b. On `tests/logs/clean.txt` the answer is more GPUs, with a gain of 12.05% at most, so the bar is 10.8%. Idle jobs at 6% gain 24.0%, and sharing at 75% and 1.2x gains 29.8%. Both pass it. At 1% idle jobs gain 6.4%, and sharing at 75% loses at 1.5x and 1.7x.
- Sharing with peak memory in the log (`sharing.py`): jobs A and B fit when peak A + peak B <= 90% of the GPU's memory. This replaces the 20% of memory, and the 20% of compute stays. A job that fits beside no other one never shares. The replay puts jobs on real GPUs: a sharing job joins the fullest GPU it fits on, or takes a free one. On an 80 GB GPU the limit is 72 GB: 30 + 40 fits, 40 + 40 does not, and a 75 GB job cannot share.
- Time limits: the estimate is the true run time.
- More GPUs: 5% and 10%, rounded, at least 1.
- Smallest jobs first: in order of expected run time x GPUs, with backfill. Jobs that have waited over 24 hours go first, oldest first. The order is looked at whenever a job arrives or ends.

Example: 4 GPUs are busy until hour 10. Then 4 GPUs x 5 h, 2 x 3 h and 1 x 2 h wait, in that order of arrival. Smallest first starts the last two at 10 and the big one at 13. In order of arrival the big one starts at 10 and the others at 15.

Savings are shown only when the replayed average wait is within 2x of the recorded one. The same is checked for one-GPU and for multi-GPU jobs. Example: 900 jobs waited 10 minutes and replay at 20, and 100 waited 120 and replay at 30. Both averages are 21 minutes, yet the 100 are off by 121 / 31 = 3.9x, so no savings are shown for them.

Who waits longer: the share of jobs whose wait grew by over a minute, the average wait of jobs that need a quarter of the pool or more, and the wait that 95 in 100 jobs were under. Random fixes use the average over the draws, and the middle draw for the last one. Groups under 20 jobs are left out.

## What one job cost
    added = waiting of all other jobs with it - their waiting without it

Example: 1 GPU. A runs from 0 to 10. B and C arrive at 1 and 2, for 1 hour each, and wait 9 hours each. Without A nobody waits, so A added 18 hours. The costs of A, B and C do not add up to the total.

## What comes first
    lead = the cheapest option with no new hardware whose gain >= 90% of the best gain, else the best

Startup lab: renting gains $11,086. Backfill gains $10,284 after $126 of staff time, which is 93%, so backfill leads. Gain is dollars a month on Overview, and the drop in waiting on Which fix.

## What a fix costs
    GPUs a month  = GPUs added x monthly ownership cost
    staff a month = payment(setup hours x pay) + hours a month x pay

payment spreads a one-time cost over the years a GPU is kept, at the same discount rate. Example: 24 hours to set up, 8 a month, $100 an hour, 10% and 3 years give $76.96 + $800 = $876.96. One GPU is $1,116.60.

## Error factor
    exp(|ln((1 + simulated minutes) / (1 + recorded minutes))|)

1.0 is exact. Misses on very short waits look small.
