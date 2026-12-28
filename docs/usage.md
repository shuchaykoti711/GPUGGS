# Using G-PUGGs

Under what future demand does buying, renting, rescheduling or optimizing GPUs become worthwhile?

G-PUGGs simulates one shared pool of identical GPUs and compares those options. The engine is plain Python with no dependencies. The web app runs the same engine in the browser, so job logs never leave the computer.

## Run the app

Needs Python 3.10 or newer and Node 22 or newer.

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e '.[dev]'
    cd web && npm install && npm run dev

Open http://localhost:5173. Open Examples to watch a made-up pool, or choose New pool and enter yours. Pools, results and logs are saved in your browser and nowhere else. Use Back up to keep a copy or move to another browser; it leaves out job logs. Inputs unlock when the engine has loaded, usually within a few seconds. After a change to the workload or pool, first results take around 5 seconds and get finer up to 60 simulated years. Changing prices or the value of an hour is immediate. Large logs take longer: a pool of 64 GPUs with 24,000 jobs in 6 months took over a minute for first results and about 7 minutes in all.

`npm run build` writes a static site to `web/dist`. `npm test` runs the web tests, including a check that the browser engine gives exactly the same results as Python.

## Command line

    gpuggs check jobs.csv --gpus 8              # what was read, and the reliability grade
    gpuggs run scenario.json --jobs jobs.csv    # results as JSON
    gpuggs report scenario.json -o report.html  # or report.md

Use Export inputs in the app to get a `scenario.json`. `--jobs` is needed only when its workload is an imported log. `check` also takes `--policy` (default `easy`) and `--partition`.

## Your own log

From Slurm, with your dates. Four weeks is the minimum; 16 are needed for a full grade, or 20 if jobs have no time limits.

    sacct -a -X -P -S 2026-01-01 -E 2026-07-01 \
      --format=JobIDRaw,User,Partition,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES > jobs.txt

Or a CSV with columns `submit`, `runtime_s` and `gpus`, and optionally `job_id`, `start`, `user`, `estimate_s`, `state`. Times are ISO 8601 or Unix seconds. Without `start`, past waits cannot be checked and no dollar advice is given.

| Grade | Rule | What you see |
| --- | --- | --- |
| Supported | 4 or more 28 day windows, typical miss at most 1.5x, better than predicting zero wait | Headline and dollars |
| Caution | 2 or more windows, typical miss at most 2x, better than predicting zero wait | Dollars, no headline |
| Not supported | Anything else | No dollars unless you choose to explore |

The grade checks past queues. It does not prove a purchase will help.

## How well does the engine reproduce real waits?

Given the arrivals that really happened, over 251 four-week windows from 73 pools of the public Helios trace:

| Method | Information used | Typical miss in mean wait | Within 2x |
| --- | --- | --- | --- |
| Backfill, true runtimes | hindsight | 1.17x | 82% |
| Backfill, estimates from each user's history | at submission | 1.29x | 68% |
| First come, first served | at submission | 1.97x | 51% |
| Predict zero wait | none | 8.73x | 16% |

This tests the queue model, not forecasting: real future arrivals are unknown when a decision is made. The worst window for estimate-based backfill missed by 328x. All windows are in `studies/helios/results/windows.csv`. To repeat it (36 MB download, about a minute):

    python studies/helios/run.py

## Limits

- One pool of identical GPUs. No priorities, node placement, preemption or GPU sharing.
- Cloud capacity is unlimited and jobs run at the same speed there.
- Default prices are examples. Replace them with quotes.
- Demand above today's in an imported log repeats recorded jobs within 12 hours, so those waits lean high.
- G-PUGGs compares options under demand you choose. It does not predict purchase returns, find the optimal purchase, or claim to be validated for capacity changes.

## Publishing the site

`.github/workflows/pages.yml` builds and deploys to GitHub Pages. It runs only when started by hand from the Actions tab, after choosing GitHub Actions as the source under Settings, Pages. Pages for a private repository needs a paid GitHub plan.

## More

[Specification](spec.md), [formulas](math.md), [engine](engine.md), [decisions](decisions.md), [worked schedules](test-cases.md).

Helios data: Hu et al., SC 2021, CC BY 4.0. Code: Apache-2.0.
