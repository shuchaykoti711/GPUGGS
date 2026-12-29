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

## Measured speedup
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

## Error factor
    exp(|ln((1 + simulated minutes) / (1 + recorded minutes))|)

1.0 is exact. Misses on very short waits look small.
