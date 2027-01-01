# Using G-PUGGs

Under what future demand does buying, renting, rescheduling or optimizing GPUs become worthwhile?

G-PUGGs simulates one shared pool of identical GPUs and compares those options. The engine is plain Python with no dependencies. The web app runs the same engine in the browser, so job logs never leave the computer.

## Only the command line

    uvx --from git+https://github.com/shuchaykoti711/GPUGGS gpuggs diagnose jobs.txt --gpus 64

Or, in a virtual environment with Python 3.10 or newer:

    pip install git+https://github.com/shuchaykoti711/GPUGGS
    gpuggs diagnose jobs.txt --gpus 64

Both were run on a Mac on 29 December 2026. They need git. If uv cannot run the Python it downloads, point it at one you have with `--python python3.13`.

## Run the app

Needs Python 3.10 or newer and Node 22 or newer.

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e '.[dev]'
    cd web && npm install && npm run dev

Open http://localhost:5173. Open an example report, or choose New pool and enter yours. Pools, results and logs are saved in your browser and nowhere else. Use Back up to keep a copy or move to another browser; it includes your model comparison and leaves out job logs. Inputs unlock when the engine has loaded, usually within a few seconds. After a change to the workload or pool, first results take around 5 seconds and get finer up to 60 simulated years. Changing prices or the value of an hour is immediate. Large logs take longer: a pool of 64 GPUs with 24,000 jobs in 6 months took over a minute for first results and about 7 minutes in all.

`npm run build` writes a static site to `web/dist`. `npm test` runs the web tests, including a check that the browser engine gives exactly the same results as Python.

### Advanced settings

| Setting | What it does |
| --- | --- |
| Most cloud GPUs at once | Jobs beyond it stay in line and take whichever GPU comes free first |
| Time to start in the cloud, cloud GPU speed | How long a cloud job takes to start, and how fast it runs next to yours |
| Never recommend GPUs this busy | Options that leave your GPUs busier than this are not recommended. 95% to start |
| Lead with a fix that needs no new hardware | It is the main answer when it gets this share of the best gain. 90% to start |
| A low and high price | Shows the best option at each, without simulating again |
| Add committed rental | Price per GPU-hour, number of GPUs and months. Paid for every hour, used or not. Empty until you add it |
| Measured run times | Times before and after a code change. The speedup is worked out from the totals. Without them a speedup is a guess: it is listed last and is never the main answer |

Each input says whether it is assumed, published, entered or measured.

## Command line

    gpuggs check jobs.csv --gpus 8              # what was read, and the reliability grade
    gpuggs run scenario.json --jobs jobs.csv    # results as JSON
    gpuggs report scenario.json -o report.html  # or .md, .csv, .json

Use Export inputs in the app to get a `scenario.json`. `--jobs` is needed only when its workload is an imported log. `check` also takes `--policy` (default `easy`), `--partition`, `--gpu-type`, `--no-slices` and `--column`.

## Your own log

From Slurm, with your dates. Four weeks is the minimum; 16 are needed for a full grade, or 20 if jobs have no time limits.

    sacct -a -X -P -S 2026-01-01 -E 2026-07-01 \
      --format=JobIDRaw,User,Account,Partition,QOS,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES,ReqTRES,AdminComment > jobs.txt

AdminComment is where [Jobstats](https://github.com/PrincetonUniversity/jobstats) keeps each job's GPU use, with its peak GPU memory. Leave it out if your site does not run it. Account and QOS are not used yet.

Or a CSV with columns `submit`, `runtime_s` and `gpus`. Without `runtime_s`, give both `start` and `end`. Optional columns are `job_id`, `start`, `user`, `estimate_s`, `state`, `gpu_util`, `gpu_mem`, `gpu_mem_gb`. The first two of these are average percent used. The last is the most GPU memory the job used on one GPU, in GB. Times are ISO 8601 or Unix seconds. Without `start`, past waits cannot be checked and no dollar advice is given. Common other names such as `created_at`, `started_at`, `finished_at`, `queued_at`, `gpu_count` and `num_gpus` are understood. For the rest, the app and the command line list the columns they found and let you match them. A column named `duration` is not read by itself, because it may be in minutes.

| Grade | Rule | What you see |
| --- | --- | --- |
| Supported | 4 or more 28 day windows, typical miss at most 1.5x, better than predicting zero wait | Headline and dollars |
| Caution | 2 or more windows, typical miss at most 2x, better than predicting zero wait | Dollars, no headline |
| Not supported | Anything else | No dollars unless you choose to explore |

The grade checks past queues. It does not prove a purchase will help.

### Why jobs waited, and which fix would help

A pool with a log that has start times opens on **Why we wait**. It splits past waiting into time when too few GPUs were free and time when enough were. **Which fix** replays your jobs with one change at a time and ranks the results.

    gpuggs diagnose jobs.csv --gpus 64
    gpuggs diagnose jobs.csv --gpus 64 -o report.html   # or .md, .csv, .json

| Setting | Meaning |
| --- | --- |
| `--policy fcfs` | Jobs start strictly in order. The default is backfill |
| `--partition NAME` | Which Slurm partition is the pool |
| `--gpu-type a100` | Which GPU type is the pool. `all` combines them on purpose, with a warning |
| `--no-slices` | Leave out jobs that used a slice of a GPU (MIG). Slices are not modeled |
| `--column submit=queued_since` | What a CSV calls one of the columns. Can be repeated |
| `--before 2026-05-10=56` | The pool had 56 GPUs before that date. Can be repeated |
| `--won-back 0.01,0.06` | GPU time held by idle jobs, when the log has no GPU use. A low and a high guess, or one number |
| `--share 0.1,0.75` | One-GPU jobs that would share a GPU. A low and a high guess, or one number. With GPU use in the log, one number, 0.5 to start |
| `--slower 1.5` | How much longer a shared job runs. Only this number is then used, even 1.2. Without it, 1.2 ranks, and 1.5 and 1.7 are replayed too, to show a range beside sharing |
| `--gpu-memory 80` | Memory of one GPU in GB. Taken from Jobstats when it is there |
| `--memory-fill 0.9` | Part of that memory two jobs may use together, at their peaks |
| `--patience 24` | With smallest jobs first, hours after which a job goes ahead of all others |
| `--enough 0.9` | A fix with no new hardware leads when it gets this share of the biggest drop |
| `--gpu-price 33000` | Price of one GPU. Resale, running costs and years stay at the example values |
| `--wage 100` | An hour of staff time |
| `--save-forecast FILE.json` | Save what this predicts before you change anything: date, version, settings, guesses, answer, waits, whether it held up, and a fingerprint of the log. No names or jobs. An existing file is never replaced |
| `--hours idle=24,8` | Staff hours for a fix: to set up, and a month after that. Also `share`, `limits`, `small` and `backfill` |

Leave out `--gpus` to see the most GPUs that were in use at once. That is a first guess, because the pool may have more.

Fixes are ranked by the change in total time from submit to finish, waiting plus running. A fix that shortens the queue but makes jobs finish later overall is never the main answer. When idle jobs are stopped, their own shorter run is not counted as a gain.

Without GPU use in the log, nobody can tell how many jobs sit idle or could share. Those two fixes are then listed apart, under "Could help, but your log cannot show how much", from a low to a high guess, and never lead.

Jobs that were cancelled before they started are counted, with how long they waited when the log has an end time. They are kept out of the replay and get no run time. Their GPU count comes from ReqTRES. Everything else left out is listed too.

If the log shows more GPUs in use than you entered, it stops and asks for the right size. If the replay is off by more than 2x, it still explains the waits but shows no savings. On the Helios logs, with estimated run times, 68% of windows were within 2x, so expect that for about a third of them.

### What a fix costs

More GPUs use the ownership formula. Other fixes need no new hardware, so they cost staff time. Setup is spread over the same years as a GPU. The default hours are guesses:

| Fix | To set up | A month |
| --- | --- | --- |
| Use backfill | 8 h | 1 h |
| Better time limits | 16 h | 4 h |
| Stop idle jobs | 24 h | 8 h |
| Let small jobs share a GPU | 40 h | 8 h |
| Smallest jobs first | 40 h | 4 h |

Change them on Which fix, under Staff time. Overview uses the same numbers, so backfill costs the same on both. In a pool without a log they are under Edit inputs, Options to compare. A fix counts as helping when it cuts waiting by 5% or more. When the replay does not match, no savings and no costs are shown.

### What comes first

If a fix with no new hardware gets at least 90% of the best gain, it is the main answer, and the best one is named second. When several do, the cheapest leads. A few percent more gain is rarely worth new hardware or a cloud bill, and it is often less than the error in the inputs. The 90% is a choice, not a measurement. Change it under Edit inputs, Advanced settings, or with `--enough`. At 100% the biggest gain always leads.

### Smallest jobs first

The job with the smallest expected run time x GPUs goes first, with backfill around it. Run times come from the log's time limits, or from each user's earlier jobs. A job that has waited over 24 hours goes ahead of all others.

Big jobs usually pay for this, so the page always shows how their waiting changes, and the longest wait. When big jobs would wait over 25% longer, the headline says so if it names this fix, and it is never the main answer.

It needs a scheduler change. Slurm's job size factor is not the same: it counts nodes or CPUs, and `SMALL_RELATIVE_TO_TIME` divides that by the time limit instead of multiplying.

### What one job cost everyone else

At the bottom of Why we wait. Your log is replayed without each of its 20 largest jobs, one at a time. The costliest is then tried up to 7 days later. The order used is the one you said the pool runs. No user is shown. The numbers do not add up across jobs.

### Files to keep

Every result can be saved as CSV or JSON, with the version, the seed and the settings that repeat it. In the app, use the Report tab, the bottom of Which fix, or the buttons on the two model pages. The CSV has three columns: `where`, `measure` and `value`. It leaves out the single simulated years and the map, which are in the JSON.

## How well does the engine reproduce real waits?

Given the arrivals that really happened, over 251 four-week windows from 73 pools of the public Helios trace:

| Method | Information used | Typical miss in mean wait | Within 2x |
| --- | --- | --- | --- |
| Backfill, true runtimes | hindsight | 1.17x | 82% |
| Backfill, estimates from each user's history | at submission | 1.29x | 68% |
| First come, first served | at submission | 1.97x | 51% |
| Predict zero wait | none | 8.73x | 16% |

This tests the queue model, not forecasting: real future arrivals are unknown when a decision is made. The worst window for estimate-based backfill missed by 328x. All windows are in `studies/helios/results/windows.csv`. In that window the pool was 98% busy. Jobs that asked for a quarter of it or more had room about 0.4% of the time, yet 99% of them started within a minute. People may have waited before they submitted, or the record may show submission late.

The average of all jobs can match while one kind of job does not. Of the 251 windows, 111 had an average wait of 10 minutes or more. 65 of those matched within 2x, and 60 of the 65 had at least 20 one-GPU and 20 multi-GPU jobs. In 22 of the 60, one of the two kinds was off by more than 2x. `python studies/helios/by_kind.py` repeats this, and every window is in `studies/helios/results/by_kind.csv`. When a kind with 20 jobs or more is off by more than 2x, the page says so under the main answer, shows no savings for that kind, and a fix that rests mostly on it cannot be the main answer.

A replay within 2x and a saving within 2x are different things. This checks the first. Nothing here checks the second.

## Repeat the studies

Each is one command. The first run of any of them downloads 36 MB of Helios data.

| Study | Command | Time |
| --- | --- | --- |
| How accurate the replay is | `python studies/helios/run.py` | about a minute |
| Is each kind of job matched? | `python studies/helios/by_kind.py` | about a minute |
| Were GPUs free while jobs waited? | `python studies/why_waiting/run.py` | about 15 seconds |
| When does sharing GPUs shorten the queue? | `python studies/which_fix/run.py` | about 6 minutes on 8 cores |
| Smallest jobs first | `python studies/which_fix/orders.py` | about half a minute on 8 cores |
| Other run time guesses | `python studies/which_fix/guesses.py` | about a minute on 8 cores |
| What does one job cost everyone else? | `python studies/job_cost/run.py` | about half a minute on 8 cores |
| Does the replay match a second cluster? | `python studies/slurm_order/run.py` | seconds, after an 885 MB download |

## Add a scheduling rule

A rule that ranks waiting jobs is one entry in `POLICIES` and one in `RANKS`. This one starts the job that asks for the fewest GPUs first:

    from gpuggs import POLICIES, RANKS, Policy, Workload, generate, simulate, summarize

    POLICIES["smallest"] = Policy("smallest", "submission", "Fewest GPUs first, among jobs that fit. Can starve large jobs.")
    RANKS["smallest"] = lambda job: job.gpus

    jobs = generate(Workload(), seed=1)
    print(summarize(simulate(jobs, 8, "smallest")).mean_wait / 3600)

Whenever GPUs come free, every waiting job that fits is started, lowest rank first. Ties go to the job that arrived first. A rank that reads `job.runtime` is hindsight, because no real scheduler knows it. Use `job.estimate`. The whole example is in [examples/new_rule.py](../examples/new_rule.py), and `tests/test_policies.py` checks it against a schedule worked out by hand. A rule that needs reservations, like backfill, is a change to `src/gpuggs/engine.py`.

## Pictures and video

Save image, under each result, saves a 1200x675 picture. It is made in the browser and nothing is uploaded.

On a Mac with Google Chrome, this records the Traffic jam replay as a 12 second video in `web/clips/`. Git ignores that folder.

    cd web && npm run dev          # in one terminal
    node scripts/clip.mjs          # in another

## Research page

`#research` lists finished studies. Each is a `studies/NAME/research.json` with `title`, `date`, `question`, `answer`, `method`, `limits` (a list) and `code` (a link). `bars` is optional and draws numbers that are in the answer. The menu links to it.

## Limits

### What is and is not modeled

| | Modeled | How, or why it matters |
| --- | --- | --- |
| Queue order | Yes | First come, first served, or EASY backfill. Smallest jobs first only in Which fix |
| Time limits | Yes | From the log, or the user's earlier jobs |
| Jobs that need several GPUs at once | Yes | All start and end together |
| Buying, renting, faster code | Yes | In dollars a month. Faster code is never the main answer without measured run times |
| A committed rental | Yes | Paid for every hour. The GPUs are taken to be as fast as yours and in the same pool |
| Cloud limits, speed and start time | Yes | Unlimited and equally fast unless you set them |
| GPU sharing | Simply | Only in Which fix. With peak memory in the log, two jobs share only if both fit. Without it, memory is not checked |
| Idle jobs | Simply | Stopped after 2 hours. Without GPU use in the log, random long jobs stand in for them |
| Priorities, fairshare, user limits | No | Can explain waits while GPUs are free |
| Which machine a job lands on | No | Free GPUs spread over machines may not fit a job |
| Preemption | No | A job keeps its GPUs until it ends |
| Mixed GPU types | No | Use one partition at a time |
| How people react to shorter waits | No | An experimental setting is off by default |

- Cloud capacity is unlimited and jobs run at the same speed there, unless you set a limit or a speed.
- Default prices are examples. Replace them with quotes.
- Demand above today's in an imported log repeats recorded jobs within 12 hours, so those waits lean high.
- G-PUGGs compares options under demand you choose. It does not predict purchase returns, find the optimal purchase, or claim to be validated for capacity changes.

## Which model should you run

1. Pick about 30 real tasks with answers you can check. Run them on each model.
2. Open Pick a model. Enter the number right, the number tested and the average seconds per prompt for 2 to 4 models, then the number of tasks and the hours you have.
3. Read the plan, whether to test more, and what you could lose by going ahead now.

Leave hours blank for no time limit. Prices, watts and the money and energy limits are under Prices, power and more. A money limit needs a price per prompt, or watts, seconds and a price per kWh. An energy limit needs watts and seconds.

With a price or watts, the page shows what 1,000 right answers cost on each model, and with two models what each extra right answer costs. A local model costs watts x seconds x the price per kWh. That leaves out the computer. A price per prompt is used first when both are entered. Local and API models can sit side by side. No API prices are built in.

Load results takes one CSV:

    prompt,model,right,seconds
    Invoice 14,Big,1,40
    Invoice 14,Small,0,12

`right` is 1 or 0. `seconds` can be left out. Use one row for each prompt and model. When two models have the same prompts, the page compares them prompt by prompt. It also takes one summary.json from Intelligence Per Watt for each model, chosen together. The page has a blank CSV and a filled sample.

Prompts are only used to match rows. They are not saved and are not in links.

## Balancing models

This page splits the work between a big model and a small one, for tasks like coding or office work done by AI models. It was called AI Model Economics before. Old links still work. It opens on published results, measured on large servers, from [Joules to GDP](https://arxiv.org/abs/2610.30858v2), Table 23, with 1,000 tasks and 55.6 kWh (200 MJ) a day. Energy is typed in kWh. Exported files and links hold it in MJ and kJ.

1. Enter what you have in a day: tasks, energy, budget, machine-hours. Leave a limit blank if you never reach it.
2. The first line says how many whole tasks to give each model. Under it is what that assumes and what runs out. It says so when the answer is not proved best.
3. The map shows the best model for other numbers of tasks and energy limits. The tables show what more of each limit is worth and what would change the answer. The map, the switching points and the value of a little more assume tasks can be split, so they are theoretical. The actual gain is in whole tasks.

For your own models, type in a success rate, cost, energy and time per task, or load `summary.json` files from [Intelligence Per Watt](https://github.com/HazyResearch/intelligence-per-watt), one per model. Files from `ipw run` and `ipw bench` work. Files from `ipw profile` have no results in them.

For a model behind an API, press Add an API model and enter its name, price per task and success rate. Leave energy blank if you do not know it. Blank is not zero: the energy limit turns off for that comparison. G-PUGGs ships no API prices or success rates.

| Field | From summary.json |
| --- | --- |
| Success rate | `resolved / queries`. Tasks that could not be scored count as failures |
| Energy | GPU + CPU energy, without grading. Memory is left out. Blank when tasks overlapped, unless the whole run was measured |
| Cost | `cost_usd`, or time and a price you enter |
| Machine time | `wall_clock_s`, only when `concurrency` is 1 |

Missing values stay blank, with a note saying why. Copy link puts every input in the address after `#`, which browsers do not send to the server.

Dollar values are expert hours times wage on benchmark tasks. They are not income, profit or measured productivity. The paper covers 220 tasks, one AI judge and one agent setup.

Your comparison is saved in the browser once you change something. Export makes a file that Import can read on another computer, and Import also accepts a backup from All pools. Opening a link or an example never replaces your own comparison unless you say so.

## Where the app lives

The address is https://gpuggs.pages.dev. The earlier one, https://shuchaykoti711.github.io/GPUGGS/, still works and gets the same updates.

Browsers keep saved work per address, so pools do not follow you to a new one. To move them:

1. Open the old address, go to All pools and press Back up.
2. Open the new address, press Restore a backup and pick the file.
3. Job logs are left out of backups. Load them again where you need them.

Both sites build from `main` after every push. `.github/workflows/pages.yml` runs the tests and publishes to GitHub Pages. Cloudflare Pages runs `npm test` and publishes the rest. If a test fails, that site stays as it was.

The build uses relative paths, so the same files work at the root of a domain or in a folder. To host your own copy on Cloudflare Pages for free, connect your fork and use these settings:

| Setting | Value |
| --- | --- |
| Root directory | `web` |
| Build command | `npm test && npm run build` |
| Output directory | `dist` |

`VITE_SITE_URL` in `web/.env` is the one place that holds the public address. It sets the canonical link and share preview. To use a custom domain, change it, add the domain in the host's own settings, check the new address, and leave the old one running so people can back up. A copy on github.io that is not the address in `VITE_SITE_URL` tells visitors where the app moved.

## More

[Specification](spec.md), [AI model comparison](bigger-model.md), [formulas](math.md), [engine](engine.md), [decisions](decisions.md), [worked schedules](test-cases.md).

Helios data: Hu et al., SC 2021, CC BY 4.0. Code: Apache-2.0.
