# G-PUGGs

Three calculators for people who pay for compute. One tells you which AI model to run on a big batch of tasks, and whether you have tested enough to choose. One works out whether a team that shares GPUs should buy more. One works out which AI model is worth the most when energy, money or time is limited.

**Live app: [gpuggs.pages.dev](https://gpuggs.pages.dev/)**

You can go straight to [which model should you run](https://gpuggs.pages.dev/#pick), the [examples](https://gpuggs.pages.dev/#examples), the [AI model comparison](https://gpuggs.pages.dev/#models) or [how it works, with sources](https://gpuggs.pages.dev/#how).

[![The opening page with the calculators](docs/home.jpg)](https://gpuggs.pages.dev/)

It runs in your browser. There is no server and no account, and job logs stay on your computer.

## Which model should you run?

For running the same kind of task many times, like labeling 3,000 documents overnight. Enter how each model did on a small test, how many tasks you have and how many hours. You get a plan, whether to test more first, and how many right answers you could miss if the scores are off.

### How this is different

Other tools ask whether one model is really better. This one asks whether you know enough to choose. The answers can differ.

Here is a made-up test. A big model got 21 of 24 right at 40 seconds each. A small one got 18 of 24 at 12 seconds. That gap is too close to call. With 8 hours on one machine:

| Tasks to do | Best plan | Need more testing? |
| --- | --- | --- |
| 3,000 | 2,400 small, 600 left undone | **No.** Small wins anywhere in the likely range |
| 1,000 | 600 big, 400 small | **Yes.** The best plan could become all small |
| 500 | All big | **Yes.** It could become all small, but being wrong costs at most about 70 correct answers |

[evalsize](https://pypi.org/project/evalsize/) plans how many prompts a test needs and checks whether a difference is real. [evalstats](https://github.com/ianarawjo/evalstats) compares models and prompts with confidence ranges and significance tests, and corrects for mistakes by AI judges. [eval-diff](https://github.com/Gamttae/eval-diff) compares two test runs, lists the prompts that broke, and can stop a release. They test whether one model is really better. G-PUGGs checks whether the choice could change, given your time, money and energy. To run the test itself, try [local_bench](https://github.com/SupermodularAI/local_bench).

## GPU Planning

Enter how many GPUs you share, how busy they are and what an hour of waiting costs you, or load a Slurm or CSV job log. G-PUGGs simulates the queue and compares buying, renting cloud, changing the scheduler and speeding up code, at today's demand and at higher demand.

![A simulated week on a shared pool, next to the same week with a different scheduler](docs/screenshot.jpg)

These are results from the built-in examples. The teams are made up and the prices are examples.

| Example | Best move today |
| --- | --- |
| Traffic jam: 16 GPUs, jobs start strictly in order | Switch to backfill. It costs nothing |
| University class: 4 GPUs, 90% busy | Buy 1 more GPU |
| Quiet lab: 8 GPUs, 35% busy | Change nothing |

It is a good fit for one pool of similar GPUs with a shared queue. It is not a good fit for mixed GPUs, or for heavy use of priorities or fairshare. [ComputeScope](https://github.com/deionchaudhary1/compute-scope) simulates mixed GPUs.

## AI Model Economics

Enter your tasks, energy, budget and machine time. It finds the mix of models worth the most within them. It opens on published results from the Joules-to-GDP paper, and you can type in your own or load files from Intelligence Per Watt.

![The energy example, which splits the work between two models](docs/models.jpg)

| Example | Answer |
| --- | --- |
| 1,000 tasks a day and 55.6 kWh (200 MJ) | 691 tasks to Gemma 4 31B and 309 to GLM 5.2 |
| 1,000 tasks a day and $500 | 581 tasks to Gemma 4 31B, 419 left undone |

The dollar values are estimated from benchmark tasks. They are not income or profit.

## Run it yourself

You need Python 3.10 or newer and Node 22 or newer.

    git clone https://github.com/shuchaykoti711/GPUGGS
    cd GPUGGS
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -e '.[dev]'
    cd web
    npm install
    npm run dev

Then open http://localhost:5173.

The GPU side also works from the command line:

    gpuggs check jobs.csv --gpus 8
    gpuggs run scenario.json
    gpuggs report scenario.json -o report.html

The [usage guide](docs/usage.md) covers log formats, every setting and hosting your own copy.

## How this was checked

710 automated tests run on every update. They cover the queue, the prices, the model solver and the app, and check that the browser gives the same numbers as Python.

I replayed the public Helios GPU trace: 251 four-week windows from 73 pools. The table shows how far the simulated average wait was from the recorded one, over the same jobs.

| Method | Typical miss | Within 2x |
| --- | --- | --- |
| Backfill, true run times (hindsight) | 1.17x | 82% |
| Backfill, run times estimated from each user's past jobs | 1.29x | 68% |
| First come, first served | 1.97x | 51% |
| Assume nobody waits | 8.73x | 16% |

The worst window with estimated run times was off by 328x. This checks the queue model with the arrivals that really happened. It does not check a forecast or a purchase.

The engine is also compared with separate code. A slower simulator that shares no code with it must give every job the same start time on random workloads. An earlier implementation, in `reference/`, must pick the same best option for the example lab at -20%, today's and +25% demand, with average waits within about 20%.

G-PUGGs was built with Claude Code.

## Repeat the results

The same inputs and seed always give the same output, in Python and in the browser.

    pytest -q                        # engine, pricing and model solver
    cd web && npm test               # the app, and browser against Python
    python studies/helios/run.py     # the Helios table, downloads 36 MB

## Limits

- It models one pool of identical GPUs. It leaves out priorities, fairshare, node placement, preemption and GPU sharing.
- Cloud GPUs are unlimited and as fast as yours unless you set a limit or a speed under Advanced settings.
- The default prices are for one NVIDIA H100 PCIe 80GB, looked up on 28 December 2026. The app shows where each came from. Put in your own quotes.
- The default 1.2x code speedup is a guess. Enter your own, or run times from before and after a change.
- It does not predict demand. You choose the levels to compare, and they have no odds attached.
- Options that leave the GPUs 95% busy or more are not recommended. You can change that cutoff.
- Which model should you run uses a cautious range check, not a probability. It assumes one prompt at a time on one machine, and test prompts that look like the real work.
- The model comparison is only as good as its inputs. The paper covers 220 tasks, one AI judge and one agent setup.

## Credits

G-PUGGs uses work by other people. None of them made, reviewed or endorsed it.

- [Joules-to-GDP](https://arxiv.org/abs/2610.30858v2), Zeinali et al., 2026. The built-in model results are from its Table 23.
- [Intelligence Per Watt](https://arxiv.org/abs/2511.07885), Saad-Falcon et al., 2025, with [code](https://github.com/HazyResearch/intelligence-per-watt) from Hazy Research. The app reads its result files.
- [Helios traces](https://github.com/S-Lab-System-Group/HeliosData), Hu et al., SC 2021, CC BY 4.0. Used to check the queue model.
- [EASY backfill](https://doi.org/10.1007/3-540-60153-8_35), Lifka, 1995. The default queue rule.
- [ComputeScope](https://github.com/deionchaudhary1/compute-scope) is a similar browser tool that also simulates mixed GPU types and which machine each job lands on. G-PUGGs shares no code with it.

More: [how the engine works](docs/engine.md), [formulas](docs/math.md), [decisions](docs/decisions.md).

Code: Apache-2.0.
