# Mathematics

## Queue
Offered load = sum(gpus x runtime) / (pool GPUs x period). Below 1 the queue settles, but close to 1 it does so slowly and the waits are very long. The app never recommends an option at .95 or above, a chosen safety margin. At 1 or above the queue never settles and averages depend on how long you simulate.

Theory checks for the engine are in `src/gpuggs/theory.py` and `tests/test_theory.py`.

## Ownership cost
    NPC = K - R / (1 + r)^T + sum over t = 1..T of O / (1 + r)^(t - 1/2)
    monthly rate q = (1 + r)^(1/12) - 1
    monthly cost = NPC x q / (1 - (1 + q)^(-12 T))

K purchase price, R resale value, O yearly operating cost, r yearly discount rate, T whole years. When r = 0, monthly cost = NPC / (12 T). Do not also subtract depreciation.

One-off engineering cost uses the same monthly conversion with NPC = hours x wage.

**Check values**
| Input | Monthly cost |
| --- | --- |
| K 24,400, resale 20%, O 2,600, r 10%, T 3 | $882.27 |
| K 3,600, resale 0, O 1,200, r 0, T 3 | $200.00 |
| Engineering 80 h x $100, r 10%, T 3 | $256.52 |

## Turnaround and net benefit
Turnaround = wait + runtime. tau is mean turnaround in hours, N is jobs per month.

    NB(v) = v x (tau_0 - tau_x) x (N_0 + N_x) / 2 - added monthly cash cost

Subscript 0 is the current pool at the same external demand and x is the option. v is dollars per job-hour of earlier results. With no induced demand, N_0 = N_x and this is v x turnaround hours saved - cost.

Extra jobs get half the time saved. This is the "rule of a half" from transport appraisal. Whether it fits GPU work is unproven, so induced demand is off by default and labeled experimental.

**Check value:** v 2, tau_0 10, tau_x 6, N_0 100, N_x 120, cost 500 gives 2 x 4 x 110 - 500 = 380.

## Induced demand
    N_x = N_0 x (tau_x / tau_0)^(-e)

tau_x depends on N_x, so solve by bisection on the demand multiplier between 1 and the largest multiplier generated. Cap and flag if the answer hits that limit. Turnaround can never end up above tau_0.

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

## Error factor
    exp(|ln((1 + simulated minutes) / (1 + recorded minutes))|)

1.0 is exact. Misses on very short waits look small.
