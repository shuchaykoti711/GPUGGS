# Launch notes

Short answers to questions people are likely to ask.

## Why not use Slurm's own tools?
Use them. `sacct` has the records, `sdiag` shows how the scheduler is doing, and `squeue --start` guesses when a waiting job will begin. They do not replay your jobs under a different rule, or put a fix next to more GPUs. G-PUGGs reads a `sacct` export and does that. If you need priorities and limits, a Slurm simulator that runs Slurm's own code is the better tool, and more work to set up.

## Why trust a simulation?
Not on faith. Every result from a log starts with the real average wait next to the replayed one. If they are more than 2x apart, no savings are shown.

On 251 four-week windows of the public Helios logs, the typical miss was 1.29x with estimated run times, and 68% of windows were within 2x. So it would show no savings for about a third of them. The worst was off by 328x. On a second cluster, CC-IN2P3, the typical miss was 1.31x and 10 of 12 periods were within 2x. This says how well past queues are repeated. It does not show that a purchase or a new setting will work. I have no before and after case yet.

Why jobs waited uses recorded times only and does not depend on the simulation.

## How do you handle priority and fairshare?
They are not modeled. User limits, preemption and node placement are left out too. If they decide most of your queue, the replay should miss, and the tool then shows no savings. A match is not proof that they do not matter, so the page always says they are not modeled.

I did try it. I replayed 34,486 jobs from CC-IN2P3 in an order based on age and fairshare, with the weights they published, and set the pass rule before looking at any waiting time. It did not match better by that rule: a typical miss of 1.21x against 1.31x for plain arrival order with backfill, but within 2x in 8 of 12 periods against 10. So I left it out.

That does not show that fairshare never matters. Their real shares are not public, so I gave everyone an equal one. It also reserved time only for the first waiting job and counted GPU time, where Slurm normally counts CPU time. And 12 periods is a small sample. [The study](../studies/slurm_order/README.md) has all of it.

## Did AI write this?
Yes, mostly. I built it with Claude Code. I chose what to build and what it may claim. The checks are open: 809 automated tests, a slower simulator written separately that must give every job the same start time, and studies on public data that one command repeats. Please report anything that looks wrong.

## How is it different from ComputeScope?
[ComputeScope](https://github.com/deionchaudhary1/compute-scope) is close. It also runs in the browser, replays Slurm and Helios jobs, and compares queue rules, buying and cloud. It handles mixed GPU types and which machine a job lands on. G-PUGGs does neither, so use ComputeScope if those matter most to you.

G-PUGGs starts earlier, with why jobs waited. It ranks fixes such as stopping idle jobs and sharing GPUs next to more GPUs, and shows no savings when the replay is far off. This is from ComputeScope's README on 29 December 2026.

## Do your sharing numbers check memory?
Only when the log has peak GPU memory for each job, as Jobstats records it. Then two jobs share only if their peaks add up to at most 90% of the GPU, and the page says how many jobs could really share. Without it the page says memory was not checked and the result may be too optimistic. How much two jobs slow each other is a guess you can change.

## Why does it not tell me to speed up my code?
Because nobody measured that. A guessed speedup is cheap on paper and would win too often. It is listed below the answer until you enter how long a job took before and after a change.

## Is this new?
Replaying logs is not. Gaikwad et al. (PEARC 2026) replay logs to see how more GPUs change waits. The fixes come from "Plenty of Room in the Middle" (Sheinberg et al., 2026). The [credits](../README.md#credits) list the rest.

## Where does my log go?
Nowhere. It is read in your browser and saved there. There is no server, and the page is blocked from connecting to other sites.
