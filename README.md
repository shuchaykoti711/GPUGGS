# G-PUGGs

Works out whether a team that shares GPUs should buy more, rent cloud, change the scheduler or speed up its code.

![A simulated week on a shared pool, next to the same week with a different scheduler](docs/screenshot.jpg)

Live app: https://shuchaykoti711.github.io/GPUGGS/

## What it does

You enter how many GPUs you share, how busy they are and what an hour of waiting costs you. You can load a Slurm or CSV job log instead. G-PUGGs simulates the queue under each option and compares waiting time and cost, at today's demand and at higher demand.

It runs in your browser. There is no server and no account. Your pools, results and logs are saved in the browser on your computer.

If you have no data, open Examples. There are six made-up teams, and you can watch a week of each queue play out.

## Is the bigger model worth it?

The AI models page compares AI models by what you run out of first: tasks, energy, money or machine time. It opens on published results from [Joules to GDP](https://arxiv.org/abs/2610.30858v2). You can type in your own numbers or load results from [Intelligence Per Watt](https://github.com/HazyResearch/intelligence-per-watt). G-PUGGs is not connected to either project.

The dollar values are estimated from benchmark tasks. They are not income or profit.

## Run it

You need Python 3.10 or newer and Node 22 or newer.

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -e '.[dev]'
    cd web
    npm install
    npm run dev

Then open http://localhost:5173.

There is also a command line version:

    gpuggs check jobs.csv --gpus 8
    gpuggs run scenario.json
    gpuggs report scenario.json -o report.html

The [usage guide](docs/usage.md) covers log formats and the command line. To run the tests, use `pytest -q` in the main folder and `npm test` in `web`.

## Does it match real queues

I replayed the public Helios GPU trace: 251 four-week windows from 73 pools. The table shows how far the simulated average wait was from the recorded one.

| Method | Typical miss | Within 2x |
| --- | --- | --- |
| Backfill, true run times (hindsight) | 1.17x | 82% |
| Backfill, run times estimated from each user's past jobs | 1.29x | 68% |
| First come, first served | 1.97x | 51% |
| Assume nobody waits | 8.73x | 16% |

The worst window with estimated run times was off by 328x. This checks the queue model with the arrivals that really happened. It does not check a forecast or a purchase.

You can repeat it with `python studies/helios/run.py`. It downloads 36 MB.

## How it compares with ComputeScope

[ComputeScope](https://github.com/deionchaudhary1/compute-scope) is a similar tool. It also runs in the browser, compares buying, scheduling and renting, and was checked on Helios data.

ComputeScope does things G-PUGGs does not. It simulates mixed GPU types and which machine each job lands on. It has more queue policies, and you can set a target for the longest waits. It needs no build step.

G-PUGGs works on a different question: which option wins as demand grows and as an hour of waiting is worth more. It simulates 60 years per option, includes speeding up code, saves your pools, and grades how well it reproduces your own log before it gives dollar advice.

If your GPUs are not all the same, or jobs often fail to fit on one machine, use ComputeScope.

## Limits

- It models one pool of identical GPUs. It leaves out priorities, fairshare, node placement, preemption and GPU sharing.
- Cloud GPUs are always available and as fast as yours.
- The default prices are for one NVIDIA H100 PCIe 80GB, looked up on 28 December 2026. The app shows where each came from. Put in your own quotes.
- The "speed up code" option assumes a speedup that you enter. G-PUGGs does not measure your code.
- It does not predict demand. You choose the demand levels to compare.
- Options that leave the GPUs 95% busy or more are never recommended. That cutoff is a safety margin I chose.

## More

[How the engine works](docs/engine.md), [formulas](docs/math.md), [decisions](docs/decisions.md).

Helios data: Hu et al., SC 2021, CC BY 4.0. Code: Apache-2.0.
