# G-PUGGs

Find the cheapest way to shorten your GPU queue.

For people who run or study shared GPUs. Load a job log and it answers two questions:

1. **Why are we waiting?** For how much of the waiting were too few GPUs free, and for how much were enough free while the job still waited?
2. **Which fix would help most?** Your own jobs are replayed with one thing changed at a time, such as backfill, stopping idle jobs, sharing GPUs, a different job order or more GPUs. Each fix gets a monthly cost.

**Live app: [gpuggs.pages.dev](https://gpuggs.pages.dev/)**. It runs in your browser. There is no server and no account, and job logs stay on your computer.

[![Which fix would help most, for a made-up team with 16 GPUs](docs/fixes.jpg)](https://gpuggs.pages.dev/)

## An example

This made-up team shares 16 GPUs, waits two hours on average and wants to buy more. The log is in this repository.

    gpuggs diagnose web/src/generated/examples/example-line.csv --gpus 16 --policy fcfs

It prints this, and more:

    For 37% of the waiting, too few GPUs were free. For the other 63%, enough were free in total, but the order, priorities, limits or free GPUs spread across machines may have held jobs back.
    Backfill gets most of the benefit here. Waiting falls by about 74%, more than 1 more GPU would do. Smallest jobs first would do more, 80% less, for about $528 a month.
    This replay does not say how many GPUs to buy. It compares time, not dollars, and tried at most 2 more GPUs (it stops near 10% of the pool, or at 1). Overview, or gpuggs report, weighs dollars and can try larger numbers, so it can name a different one.

    Which fix would help most, over 3 periods
      Smallest first, if run times were known 3,177 h sooner   at most 80% less          a ceiling   worse in 0
      Smallest jobs first                     3,175 h sooner   80% less               $528 a month   worse in 0
      Use backfill                            2,940 h sooner   74% less               $126 a month   worse in 0
      2 more GPUs                               428 h sooner   11% less             $2,233 a month   worse in 0
      1 more GPU                                344 h sooner   9% less              $1,117 a month   worse in 0
      Hours are the change in total time from submit to finish, waiting plus running, over all jobs.
      Cheapest fix that helps: Use backfill, about $126 a month for 74% less waiting. Biggest drop: Smallest jobs first, 80% less, about $528 a month.

GPU costs come from the price, resale and running costs. The other fixes need no new hardware, so they cost staff time. Those hours are my guesses, and you can change them.

The cheapest fix that gets most of the benefit comes first. If a fix with no new hardware gets at least 90% of the best gain, it is the main answer and the best one comes second. You can change the 90%.

It also shows what one job cost everyone else. Here, one 10-GPU job added about 866 hours of waiting for others.

No log? Enter your GPUs, how many people share them, how busy they are and a typical job length. You get fixing, renting and buying side by side in dollars a month. That is less certain than using a log.

## What the studies found

These three use Helios, a public record of real GPU clusters. A fourth, on another cluster, is under [How accurate it is](#how-accurate-it-is).

[Were GPUs free while jobs waited?](studies/why_waiting/README.md) Mostly not: for 82% of the time jobs spent waiting, too few GPUs were free. In about 1 busy period in 10, at least half of the waiting happened with enough GPUs free.

[When does sharing GPUs shorten the queue?](studies/which_fix/README.md) Where one-GPU jobs used 10 to 30% of the GPU time, sharing cut waiting by 44% in the typical period, and where they used under 2% it did almost nothing. Shared jobs also run longer, which took back most of what it saved. The same study put the smallest jobs first: 14% less waiting in all, but big jobs waited 90% longer.

[What does one job cost everyone else?](studies/job_cost/README.md) Of the largest jobs, 63% cost others almost nothing. In the typical busy period, the costliest one accounted for 31% of all the waiting.

The second and third are exploratory, because their plans were written after a first look at the same data.

## How accurate it is

I replayed 251 four-week windows from 73 Helios pools. The table shows how far the simulated average wait was from the recorded one, over the same jobs.

| Method | Typical miss | Within 2x |
| --- | --- | --- |
| Backfill, true run times (hindsight) | 1.17x | 82% |
| Backfill, run times estimated from each user's past jobs | 1.29x | 68% |
| First come, first served | 1.97x | 51% |
| Assume nobody waits | 8.73x | 16% |

**It often says no.** When the replay is off by more than 2x, no savings or costs are shown. With estimated run times, 68% of these windows were within 2x, so it would show no savings for about a third of them.

**A good average can hide a bad one.** Of the windows with an average wait of 10 minutes or more, 60 passed that check and had at least 20 one-GPU and 20 multi-GPU jobs. In 22 of the 60, one of the two kinds was still off by more than 2x. The page says so and shows no savings for that kind. A close replay also does not mean that the savings are right within 2x. Nothing here checks those.

**The worst window was off by 328x.** The pool was 98% busy. Jobs that asked for a quarter of it or more had room about 0.4% of the time, yet 99% of them started within a minute. People may have waited before they submitted, or the record may show submission late. The log cannot say which.

**A second cluster.** I also replayed 34,486 jobs from CC-IN2P3, a computing center in France, and tried ordering them by age and fairshare as Slurm does. The plan and the pass rule were written first. These are the 12 periods kept for the test, with time limits as the estimates:

| Order | Typical miss | Within 2x |
| --- | --- | --- |
| Arrival order with backfill, as in the app | 1.31x | 10 of 12 |
| Slurm style, Fair Tree by user | 1.21x | 8 of 12 |
| Slurm style, Fair Tree by account | 1.28x | 9 of 12 |
| Slurm style, classic by user | 1.33x | 7 of 12 |
| Slurm style, classic by account | 1.30x | 8 of 12 |

The Slurm-style order did not pass. It had to have a lower typical miss and at least as many periods within 2x. It is not in the app. It also differs from real Slurm in three ways: it reserves time only for the first waiting job, it counts GPU time instead of CPU time, and everyone has an equal share on one level because the real shares are not public.

12 periods is a small sample. Over all 23, arrival order had 1.33x and 17 of 23, and jobs that need several GPUs were matched much worse. The sharing rule was not tested on this data. [The study](studies/slurm_order/README.md) has the rest.

This checks past queues. It does not check a forecast or a purchase.

## Limits

- One pool of identical GPUs. Priorities, fairshare, user limits, node placement and preemption are not modeled.
- GPU sharing is modeled only in Which fix. Two jobs share only if their peak memory fits, when the log has it. Without it, memory is not checked and the result may be too optimistic.
- People may submit more once waits fall, so real gains are probably smaller.
- A log cannot say why a job waited while enough GPUs were free.
- The dollar comparison does not predict demand. You choose the levels to compare.
- Cloud GPUs are unlimited and as fast as yours unless you set a limit or a speed.
- The staff hours for each fix are guesses, not measurements.
- Prices are examples for one NVIDIA H100 PCIe 80GB, looked up on 28 December 2026. Put in your own quotes. The 1.2x code speedup is a guess, so it is listed but never the main answer until you enter times you measured.

The usage guide has a [table of what is and is not modeled](docs/usage.md#what-is-and-is-not-modeled).

## Try it on your own log

With [uv](https://docs.astral.sh/uv/), nothing to install first:

    uvx --from git+https://github.com/shuchaykoti711/GPUGGS gpuggs diagnose jobs.txt --gpus 64

With pip and Python 3.10 or newer:

    pip install git+https://github.com/shuchaykoti711/GPUGGS
    gpuggs diagnose jobs.txt --gpus 64

`jobs.txt` is your job log and 64 is the number of GPUs in the pool. The log is read on your computer and stays there.

## Run it yourself

You need Python 3.10 or newer. The app also needs Node 22 or newer. Check with `python3 --version` first, because the Python that comes with a Mac is 3.9. If yours is older, install a newer one and use its name below, such as `python3.13`.

    git clone https://github.com/shuchaykoti711/GPUGGS
    cd GPUGGS
    python3 -m venv .venv
    source .venv/bin/activate
    pip install --upgrade pip
    pip install -e '.[dev]'
    gpuggs diagnose web/src/generated/examples/example-line.csv --gpus 16 --policy fcfs

For the app:

    cd web
    npm install
    npm run dev

Then open http://localhost:5173.

The [usage guide](docs/usage.md) covers log formats, every setting, repeating the studies, and [adding your own scheduling rule](docs/usage.md#add-a-scheduling-rule). The same inputs and seed always give the same output, in Python and in the browser. 878 automated tests run on every update.

## More tools

[Which model should you run?](https://gpuggs.pages.dev/#pick) is for running the same kind of task many times. Enter how each model did on a small test. You get a plan, whether you have tested enough to choose, and with a price or watts, what 1,000 right answers cost on each. Local and API models can be compared.

[Balancing models](https://gpuggs.pages.dev/#models) splits the work between a big model and a small one when tasks, energy, money or machine time run out. The starting numbers come from the Joules to GDP paper and large servers. Its dollar values are estimated from benchmark tasks. They are not income or profit.

## Credits

G-PUGGs is not connected to any of these authors. None of them made, reviewed or endorsed it.

**Built on**
- [Plenty of Room in the Middle](https://arxiv.org/abs/2610.36329), Sheinberg et al., 2026. The fixes follow its suggestions.
- [Helios traces](https://github.com/S-Lab-System-Group/HeliosData), Hu et al., SC 2021, CC BY 4.0. The test data.
- [CC-IN2P3 2024 Workload Dataset](https://zenodo.org/records/18668107), Cochard and Simon, 2026, CC BY 4.0, described in [their paper](https://arxiv.org/abs/2606.05914). The second cluster.
- [EASY backfill](https://doi.org/10.1007/3-540-60153-8_35), Lifka, 1995. The default queue rule.
- [Smallest area first](https://hal.science/hal-02237895), Carastan-Santos et al., CCGrid 2019. The rule behind smallest jobs first. I read its abstract, not the full paper.
- [Joules-to-GDP](https://arxiv.org/abs/2610.30858v2), Zeinali et al., 2026, and [Intelligence Per Watt](https://arxiv.org/abs/2511.07885), Saad-Falcon et al., 2025. For the AI model tools.

**Closest work**
- [Gaikwad et al., PEARC 2026](https://doi.org/10.1145/3785462.3815898), replay past jobs in first come, first served order to see how adding GPUs, CPU cores or nodes changes waits. I read a summary of it, not the full paper.
- [Jeon et al., USENIX ATC 2019](https://www.usenix.org/conference/atc19/presentation/jeon), study why jobs waited on a Microsoft GPU cluster. They separate waiting on a team's quota from waiting for GPUs that sit close together.
- [Jobstats](https://github.com/PrincetonUniversity/jobstats) records how much each Slurm job uses its GPUs. G-PUGGs reads its summaries.
- [Open XDMoD](https://open.xdmod.org/) reports use and wait times from a cluster's job records.
- [Slurm simulators](https://ubccr-slurm-simulator.github.io/) run Slurm's own code on past jobs, so they can test priorities and limits that G-PUGGs leaves out.
- [ComputeScope](https://github.com/deionchaudhary1/compute-scope) is the most similar tool. It also runs in the browser, replays Slurm and Helios jobs, and compares queue rules, buying and cloud. It covers mixed GPU types and which machine each job lands on, which G-PUGGs does not. G-PUGGs adds why jobs waited, the ranked fixes, and hiding savings when a replay is far off.

**Interface:** tables, buttons, tabs, fields, menus and other controls from [OpenUI](https://github.com/thesysdev/openui), MIT.

To cite it, see [CITATION.cff](CITATION.cff).

More: [how the engine works](docs/engine.md), [formulas](docs/math.md), [decisions](docs/decisions.md).

Code: Apache-2.0.
