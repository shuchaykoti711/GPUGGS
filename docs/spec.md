# G-PUGGs specification

G-PUGGs answers: **under what future demand does buying, renting, rescheduling or optimizing GPUs become worthwhile?** For one shared pool of identical GPUs, roughly 8 to 64.

Out of scope: MFU, runtime prediction, networking models, spot, MIG, mixed GPU types, priorities, multi-cloud, LLM inference planning beyond sections 10 and 11, accounts, any backend, live price scraping.

## 1. Engine: cloud overflow
Extend `simulate` with an optional overflow rule. Everything else in the engine stays as it is.

```python
Overflow(max_wait, provision=600, capacity=None, speed=1)   # seconds, cloud GPUs, times as fast as an owned GPU
simulate(jobs, gpus, policy="easy", overflow=None) -> Result   # Result gains .cloud: tuple[bool, ...]
```
- A job that has not started locally `max_wait` seconds after submission leaves the queue for cloud. It starts at submit + max_wait + provision. That time is its wait.
- At the same instant, finish jobs, add arrivals, start or backfill locally, and only then overflow what is still overdue. If the head leaves, run the policy again for the new head at the same instant.
- A job larger than the pool goes to cloud at once, with wait = provision. Without overflow it stays an error.
- Cloud capacity is unlimited and runtime is unchanged unless the user sets a limit or a speed. Say so in the UI.
- With a limit, a job holds its cloud GPUs from when it leaves the queue until it ends, start-up included. Overdue jobs that do not fit stay in line, oldest first, and may still start locally. A job too large for both the pool and the limit is an error.
- Tests: extend the reference simulator and compare on random workloads; max_wait = 0 sends every job that cannot start at once; a huge max_wait equals no overflow. `reference/overflow.c` is a separate implementation to compare against if a case is unclear.

## 2. Options
| Kind | Parameters | Effect | Added monthly cash |
| --- | --- | --- | --- |
| keep | none | current pool and policy | 0 |
| buy | add_gpus | more GPUs | add_gpus x monthly ownership cost |
| rent | max_wait_h | overflow rule | cloud price x cloud GPU-hours + fee x cloud jobs |
| commit | gpus, price per GPU-hour, months | the rented GPUs join the pool | gpus x price x 730, used or not |
| reschedule | policy | fcfs to easy | staff time, the same as backfill in section 12 |
| optimize | speedup, share of jobs, engineering hours, wage | runtime and estimate divided by speedup for a fixed seeded share of jobs | engineering cost per month |

Optional inputs, left out of a scenario when unused: `pool.cutoff` (the busy level above which nothing is recommended, .5 to .99, default .95), `cloud.max_gpus`, `cloud.speed`, `price_range` (a low and high price for GPUs and cloud, which reprices without simulating), `enough` (section 4, .5 to 1, default .9), `staff` (hourly rate, and hours to set up and hours a month for each fix), `options[].other_cost` and `options[].measured` (run times before and after; the speedup is total before over total after, rounded down).

**A committed rental** is optional and never in the default list, and no price is suggested. It also says: "Committing is worth it if you use these GPUs more than X% of the time", with X the committed price over the hourly cloud price.

**A guessed speedup is never the answer.** An optimize option leads, is best, is safest or appears in what would change only when it has measured run times. Otherwise it is priced and listed last, marked "if you can make jobs 1.2x faster", with what it would be worth under the answer.

Offer reschedule only when the current policy is fcfs. Show sjf_oracle, if at all, as a hindsight bound and never as an option. The user can edit the list: default is keep, buy 1, buy 2, buy 4, rent after 4 h, rent after 24 h, optimize 1.2x.

`easy` needs estimates. For imported logs use time limits when present, otherwise `with_history_estimates`.

## 3. Demand
**Scenarios** are named multipliers the user can edit. Defaults: -20%, same, +25%, +50%, +100%. No probabilities are attached, and results are never averaged across scenarios.

**Replicates.** Each simulates 12 months after a 2 month warm-up. Score only jobs submitted after warm-up; let every job finish.
- Synthetic: one seed per replicate.
- Imported: draw whole weeks with replacement until the period is filled. Needs at least 4 full weeks; otherwise allow exploration only.

**Nested scaling.** Give each base job one uniform number u. For demand m, keep copy k (0, 1, 2, ...) when k + u < m. Copy 0 is the job itself; later copies move by a seeded uniform shift of up to 12 hours either way. At m = 1 this returns the original jobs exactly, and higher demand always contains lower demand. Never stretch runtimes to add load.

For synthetic workloads, copy k above 0 is not a copy: it is the job from an independent workload drawn from the same settings, kept by the same rule. Real copies share a runtime and arrive within hours of each other, which makes long jobs cluster and overstates waits (see docs/decisions.md). Imported logs use shifted copies, and the app says that this makes waits at higher demand lean high.

Use the same replicates for every option and scenario so that differences are not noise.

**Induced demand.** Off by default, labeled experimental, elasticity slider 0 to 2. Formula in docs/math.md.

## 4. Results
For each scenario and option, across replicates: mean wait, mean turnaround, cash per month, cloud GPU-hours, expected net benefit, share of replicates above zero, 10th percentile, mean of the worst tenth, load on owned GPUs.

**Separate simulation from pricing.** Store turnaround hours, jobs, cloud GPU-hours and cloud jobs per replicate. Changing v, prices, ownership costs or wages must only redo arithmetic, with no new simulation. This is what makes the app feel instant.

**Overload rule.** Load on owned GPUs = GPU-hours not sent to cloud / GPU-hours available.
- Below 95% is normal. From 95% to under 100% means very long waits and little headroom. At 100% or more demand exceeds capacity and the queue keeps growing. Never say the queue keeps growing below 100%.
- Never pick an option at the cutoff or more as best. The cutoff is a chosen safety margin, 95% unless the user changes it, not a limit of the queue. The levels above and the overload warning do not move with it.
- If the current pool is at 95% or more, hide net benefit in that scenario and rank the remaining options by total cost: cash + v x turnaround hours. Say which of the two levels it is.

**Best option** per scenario: highest expected net benefit among options that can carry it. **What comes first.** If an option with no new hardware (reschedule or optimize) gets at least 90% of the best option's net benefit, the cheapest such option is the main answer, and the best one is named second with its gain. The 90% can be changed. It does not apply when the current pool is overloaded, where options are ranked by total cost. What would change the answer, break-even prices and the safest option go by gain alone, and say so.

**Safest option:** smallest largest-regret among options that carry every scenario. Baseline cancels in regret, so it still works when the current pool is overloaded.

**Value of an hour (v)** is dollars per job-hour of earlier results. Also show unique-user queue hours, where each hour counts once per user with a job waiting, so users see that 50 queued jobs may be one person. Do not call it lost working time.

**What would change the answer.** For each demand level: the GPU price, cloud price and value of an hour at which the best option changes, and the two demand levels it changes between. Prices are found by arithmetic. The exact demand in between is not worked out, because it was not simulated. Demand levels are not probabilities.

**Check against reference/demand_map.csv.** Same lab: 8 GPUs, exact load 0.70, median runtime 1.187 h, sigma 1.8, cap 168 h, default GPU mix, policy easy_oracle, ownership $882.27, cloud $2.73, optimize 1.2x on all jobs for $256.52. Counting the guessed speedup, expect the same best option at v = 1 for every scenario from -20% to +25%, and mean waits within about 20% in stable rows. Random streams differ, so exact matches are not expected. Expected order at v = 1: optimize, optimize, rent after 4 h, for -20%, same, +25%. The last is close to other options.

## 5. Import
**CSV columns:** job_id, submit, start, end, runtime_s, gpus, user, estimate_s, state, gpu_util, gpu_mem (average percent), gpu_mem_gb (peak on one GPU). Required: submit, gpus, and runtime_s or both start and end. Times are ISO 8601 or Unix seconds.

**Slurm,** pipe-separated with header:
```text
sacct -a -X -P -S 2026-01-01 -E 2026-07-01 \
  --format=JobIDRaw,User,Account,Partition,QOS,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES,ReqTRES,AdminComment
```
- AdminComment holds the Jobstats summary at sites that run it. Average GPU use and memory are read from it. An unreadable or missing summary is unknown, never zero.
- Submit time is Eligible, so dependency holds are not counted as queueing. Fall back to Submit if it is missing.
- GPUs come from `gres/gpu=N` in AllocTRES; if absent, sum `gres/gpu:type=N`. Do not count both.
- Timelimit looks like [DD-]HH:MM:SS, or UNLIMITED / Partition_Limit (no estimate).
- Drop rows without GPUs, never started, still in line, still running or with zero runtime, and list how many of each. Jobs that ended before they started are counted apart, with how long they waited when there is an end time and their GPUs from ReqTRES. They get no run time and are never replayed. Keep failed, cancelled and timed-out jobs that used GPUs.
- If there are several partitions or GPU types, list them with job counts and ask the user to pick one. Types can be combined on purpose, with a warning under the answer. Slices of a GPU such as `1g.10gb` are not modeled: say how many jobs use them and offer to leave those out.
- CSV columns may have common other names, such as `created_at` or `gpu_count`. For the rest, list the columns found and let the user match them. Pool size comes from the user. Suggest the peak number of GPUs in use.
- Times have no timezone: treat them as one clock and warn about daylight saving changes.
- Return a quality report: rows read, kept and dropped by reason, share of GPU-hours dropped, date range. Stop if more than 10% of GPU-hours are unusable.
- Hash user names on import. Parse with the standard csv module, handle bad rows without crashing, and set a clear size limit.

## 6. Backtest and reliability grade
Replay each consecutive 28 day window with `replay_window`, skipping the first 28 days when estimates come from history. Compare mean wait with `error_factor`, both over the same jobs. Jobs larger than the pool cannot be replayed, so leave them out of both and report how many.

| Grade | Rule | Effect |
| --- | --- | --- |
| Supported | 4+ windows, median factor <= 1.5, lower median error than predicting zero wait | Show recommendation |
| Caution | 2+ windows, median factor <= 2, lower error than zero wait | Show results and the reason, no headline recommendation |
| Not supported | anything else, or no start times | No dollar advice; exploration allowed |

Thresholds are proposals; keep them as named constants. The backtest uses the policy the user says the pool runs. Always show: "This checks past queues. It does not prove a purchase will help." Synthetic data shows "Example workload, exploration only".

## 7. Web app
Vite, React, TypeScript, Observable Plot. Pyodide runs in a web worker with the built `gpuggs` wheel. Static files only, no backend, relative asset paths for GitHub Pages. Serve Pyodide from the app's own files if practical, otherwise a pinned CDN version.

The app is a workspace of saved GPU pools. A sidebar lists them on every page (phones use the list on the opening page). Interface text is short. The page is in the address, so Back and reload work.

**Pools (opening page).** Every pool with what to do first, monthly gain and date. For a pool with a log this is the answer of Which fix, when that needs no new hardware. Then buying, renting and scheduling come second. After the pools, then recent results, and the data section with backup and restore. It has three entries: a shared cluster (load a log), a startup (a few numbers, no log) and models at home (Which model should you run). Below them a rack has one slot for each feature. Each slot has a small picture from its example and opens it. Until the person adds a pool of their own the page also shows the pug, the headline, one main button that opens the finished Blocked line report and what to do in three steps. A short How it works with its sources links to the full method.

**New pool.** An ordinary form: name, GPUs, jobs (described with people, how busy and a typical length, or a log file), how jobs start, and without a log the value of an hour. With a log that is asked on Compare. A log shows the `sacct` command above the file picker, and its partitions, GPU types, slices and most GPUs in use before the pool is made. Everything else starts from the example. The pug sits on a rack with one bay per GPU, filled to the load. It also says what the tool fits and does not fit.

**One pool.** Editable name, Duplicate, Delete (two steps), and inputs in a panel on the right (a drawer on small screens), closed until asked for. The answer, its caveats and the main picture are open. Long tables are folded under their headings. Tabs: Why we wait and Which fix (section 12, only for logs with start times, and first), Overview (1, 2 and what would change it), Watch, Compare (3 and 4), History, Accuracy (5 and limits) and Report.

**Research.** Reads finished studies from `studies/*/research.json`. One column like an article, with the questions as an index on the left. Linked from the menu since the first two.

**Watch.** One simulated week played back, the current pool beside one option with the same jobs. Each block is a GPU. It shows who is waiting and the hours spent waiting so far. Play, pause, speed and a slider. The jobs and starts come from the engine (`src/gpuggs/replay.py`).

**Examples.** A list in three groups (jobs are stuck, buy or rent, which AI model) with the chosen example beside it, its GPUs drawn as blocks. Five real questions with made-up numbers come first in their group, and each opens on its answer and ends with what to do next: jobs stuck beside free GPUs, 4-GPU jobs that wait for days, buy or rent, a local model or an API, and a bigger model overnight. `tests/test_rightcost.py` checks that each answer still fits its story. The other made-up pools open on Watch with finished results, or on Why we wait when they have a job log. A made-up job log can be loaded to try the import. A link to any built-in example opens it, also in a browser that never had it.

**History.** Each finished result with the inputs that changed, a note, and a button to go back to those inputs. Trying several values of an hour in a row makes one entry.

**Storage.** Pools, results, history and job logs are saved in the browser's own database (IndexedDB) as they change. Nothing is sent anywhere, and a content security policy stops the page from connecting to other sites. A saved pool opens with its results and does not simulate again. Deleting a pool deletes everything stored for it. A backup file has a version, holds pools, history, the model comparison and the model test, and never job logs. Restoring checks every field, refuses newer versions, and never replaces a model comparison or test silently. Saved work belongs to one web address, and the app says so. An address the app has left shows where it moved.

1. **Answer.** First one action, such as "Switch to backfill. It needs no new hardware, and about $126 a month of staff time." Directly under it, what that assumes, and whether it rests on a guess. Then one line across demand levels, such as "At today's demand, speeding up code pays best. At +25%, renting after a 4 hour wait takes over." Built from results, with the reliability badge beside it. When faster code is best today, the headline states the hours and speedup it assumes, links to the input, and names the best option that needs no speedup. The report does the same. Save image makes a 1200x675 picture of the action, the assumption and the map, in the browser.
2. **Decision map.** Demand on one axis, v on the other, cells labeled and colored by best option. Neighboring cells with the same answer join into one region, named once. Demand the current pool cannot carry is marked "little headroom" or "over capacity". Clicking a cell selects it for the views below. The safest option is stated under the map.
3. **Outcomes** for the selected cell: every option with cash, wait, expected net benefit, chance it pays off, 10th percentile. A chart shows the spread across replicates.
4. **Marginal GPUs.** Net benefit of each added GPU over the previous one, 1 to 8.
5. **Backtest.** Recorded against simulated wait per window. For synthetic data, explain how to import a log.

**Inputs:** workload (example, synthetic controls, or import), pool (GPUs, policy), ownership, cloud, options, scenarios, experimental induced demand. Rarely needed ones sit under Advanced settings. Every field has a unit, a sensible default and a label for where its value came from: assumed, published, entered or measured. Results are labeled simulated. Default prices show a date and "example" label.

**Speed**
- The opening words and the main button are in the HTML, so they show before any script loads. A press before the app is there is remembered.
- First paint must not wait for Pyodide. On the opening page the engine loads after the example behind the main button. Ship precomputed results for the examples as JSON, generated by a script from the Python engine, and show them at once.
- Then load the engine in the background and enable changes.
- Run simulations progressively: 10 replicates first, then up to 60, updating the charts and showing progress. Cancel stale runs when inputs change.
- Changing v or prices updates instantly without simulating.

**States to design:** a pool's first run, storage blocked, job log missing, engine loading, engine failed to load, running, bad file with the reason, fewer than 4 weeks of data, no option carries the demand, nothing beats keep.

**Look.** A calm, precise technical tool. Dark only, tabular numbers, one accent color plus a colorblind-safe palette for the options, the same option color everywhere. Text labels as well as color. Keyboard usable. Sofia Sans for text and its extra condensed cut for headings, served with the app. Neutral dark surfaces, and an accent taken from the pug's fur. The pug is in the logo and on the opening page. No gradients, shadows, cards, pills, icons in boxes or decorative animation. Works at 375 px wide without sideways page scrolling.

## 8. Report and CLI
**Files:** every result as CSV or JSON, with version, seed and settings (`export.py`). **Report:** self-contained HTML and Markdown from the same Python function. Purpose, answer line, inputs with price dates, reliability grade, results table for each scenario, safest option, what would change the answer, limits, and version, seed and input hash. Escape all imported text.

```text
gpuggs check jobs.csv --gpus 8          quality report and grade
gpuggs run scenario.json [--jobs FILE]  results as JSON
gpuggs report scenario.json -o report.html
gpuggs diagnose jobs.csv --gpus 64 [-o FILE]   why jobs waited, and the ranked fixes
```
Use argparse. File access lives only in cli.py. The scenario JSON is the same object the web app edits, versioned with `schema_version`, and the app can load and save it.

## 9. Done when
- All Python and web tests, lint and the production build pass from a fresh clone.
- Python and the browser give the same result for the same scenario and seed. Test this by running the engine through Pyodide in Node.
- The examples show results before Pyodide loads, and changing v never triggers a simulation.
- A Slurm export and a CSV both import, and a broken file explains what is wrong.
- docs/usage.md lets a new user run the app, the CLI and the Helios study.

## 10. Balancing models
The page is called Balancing models, with "Split the work between a big model and a small one." A second mode, approved on 28 December 2026: which AI model to use when tasks, energy, money or machine time run out. The full specification is [bigger-model.md](bigger-model.md). It shares the app shell and the browser engine with the pools. It does not touch the queue simulation.

## 11. Which model should you run
A third mode, approved on 28 December 2026: which of 2 to 4 models to run on a batch of tasks, and whether the test scores are enough to choose. Code in `modelpick.py`, formulas in [math.md](math.md). It reuses `whole_tasks`, the Wilson range and the Intelligence Per Watt importer.

**For** running the same kind of task many times. Not for casual chat. The score is correct answers, never dollars.

**Inputs.** For each model: name, number right, number tested, average seconds per prompt. For the job: tasks and hours. Under Prices, power and more: price per prompt, watts, a price per kWh, a money limit, an energy limit, and two boxes, for different prompts and for an AI judge. A number is needed only when its limit is set. Missing is never zero. Results can be typed, or loaded from a CSV with `prompt, model, right, seconds` or from one summary.json for each model.

**Answer, in this order.** The plan and what is left undone. Whether to test more. The risk, in correct answers. One next action. For two models, whether one is clearly better. When one model is at least as good on everything entered, and faster, cheaper or lower power, it just says to use it. No statistics words above How this works.

**Cost.** With a price or watts, the cost per 1,000 right answers for each model. For two, "Each extra right answer costs about $X and Y seconds", and that the difference may not be real when the scores are too close to call. People enter their own API prices.

**Warnings.** Fewer than 20 prompts, different prompts, an AI judge. A line always says the test prompts must look like the real tasks.

**Page.** `#pick`, in the menu under AI models and on the home page. Test results on one side, the answer on the other. Opens on the 3,000 task example, which is made up and says so. The other two worked cases are one click away. Saved numbers are never replaced without a yes. Copy link and Save image. Links hold names and numbers, never prompts or answers. No benchmark runner.

## 12. Why are we waiting, and which fix would help most
Approved on 28 December 2026. Code in `waiting.py`, `fixes.py`, `jobstats.py` and `diagnose.py`, formulas in [math.md](math.md). For any log with start times.

**Why we wait** uses recorded times only. Each wait over a minute is split into time when too few GPUs were free and time when enough were free. Jobs that held GPUs and barely used them are a part of the first, shown only when the log has GPU use. Without it the page says this could not be checked. The page says what the log cannot show, then what to do next. It never says to buy first when most waiting happened with enough GPUs free.

**What a fix costs** (`fixcost.py`). GPUs use the ownership formula. Other fixes cost staff time: setup hours and hours a month at the hourly rate, marked as a guess, with an edit link. Say "no new hardware", never "free". One line names the cheapest fix that cuts waiting by 5% or more, and the biggest drop. Sharing shows the running time it adds beside the waiting it saves. No match, no savings and no costs.

**Pool size.** Earlier sizes can be entered with dates. If more GPUs were in use than the pool has, stop and ask for the right size.

**Which fix** replays the same jobs with one thing changed, and ranks them by the change in total time from submit to finish, waiting plus running, shown apart. A fix that makes jobs finish later overall is never the main answer. A stopped idle job's own shorter run is not a gain. It tries: backfill when it is not used, stopping idle jobs, sharing GPUs, exact time limits, smallest jobs first, and 5% and 10% more GPUs, at least 1. Beside the answer it says that it compares time, not dollars, how many GPUs it tried at most, and that this is not how many to buy. The dollar answer for a log says the same the other way round. The rule of section 4 decides what leads, with the drop in total time as the gain. Without GPU use in the log, idle jobs and sharing rest on guesses. They are listed under "Could help, but your log cannot show how much", from a low to a high guess that can be changed (1% and 6%, 10% and 75%), and never lead. Then say what to measure. One bar chart. One small table says for every fix how many jobs wait longer, how the largest jobs fare, and the wait 95 in 100 jobs were under. One-GPU and multi-GPU jobs are shown apart. Assumptions can be changed, and what each fix takes is stated.

**Smallest jobs first.** Code in `smallest.py`. Size is expected run time x GPUs. The smallest is first in line, with backfill around it. A job that has waited over 24 hours, which can be changed, goes ahead of all others, oldest first. A second row with true run times is labeled hindsight, has no price and never leads. The change for big jobs (a quarter of the pool or more) and the longest wait are always shown. If big jobs would wait over 25% longer, it cannot be the main answer, and any headline that names it says so.

**What one job cost everyone else.** Code in `jobcost.py`, shown on Why we wait after the fixes are ranked, for logs the replay matches. The log is replayed without each of its 20 largest jobs by GPU time. One line for the costliest, a table of five (day, GPUs, hours, waiting added), and the costliest again up to 7 days later, labeled hindsight. It says the job may have been worth it, that the numbers do not add up, and that people would have acted differently. No user or account, and never the word blame.

**Match.** Every result starts with real against replayed waits, for one-GPU and multi-GPU jobs. If the average is off by more than 2x, waits are explained but no savings are shown. If one kind with 20 jobs or more is off by more than 2x, say so directly under the main answer and show no savings for that kind. A fix that gets most of its saving from it cannot be the main answer. Never suggest that a replay within 2x means savings within 2x.

**Always say:** Slurm priorities, fairshare and limits are not modeled. People may submit more once waits fall. Low use is not always waste. Without peak memory in the log, "Memory was not checked, so this may be too optimistic." No user is named or ranked.

**Storage.** The settings are kept with the pool and are in backups. The finished diagnosis is kept with the results and is not. Every result keeps the version of the engine it came from. One from another version is not shown: an unchanged example gets the result that ships with the app, and the rest say "Updating this report" until the new one is ready. Inputs and logs stay.

**Research.** `studies/why_waiting/`, `studies/which_fix/` and `studies/job_cost/`, linked from the menu.

## 13. Does the answer hold up
Approved on 31 December 2026, as a small addition to section 12. Two parts, both about the guesses behind the replay.

**Slowdown range.** How much sharing slows jobs is a guess, so sharing is replayed at 1.2x, 1.5x and 1.7x with the same random draws. Only 1.2x ranks. A number that someone gives is the only one used, even 1.2. Without GPU use in the log, the low and the high share of jobs that share are each replayed at all three. The extra replays come after the ranking, so they never hold up the main answer. The range is shown beside sharing, such as "4,627 to 21,534 h sooner, depending on how much sharing slows jobs". If the low end is later, it says so: "463 h later to 106 h sooner". In saved pools and backups from before this, 1.2 is the default and any other number was given.

**One line under the replay's answer.** It is worked out with the prices, because prices and the share of the best gain that is enough can change the answer without a replay. It takes the fix that the answer names and checks it at every guess replayed: the slowdown, and without GPU use also the share of jobs that share and the time held by idle jobs. Each fix is replayed alone, and two are never replayed together.
- The answer holds up if that fix always saves time and always gets at least the "enough" share (default 90%) of the best gain.
- Fixes that cannot be the main answer do not count: ceilings, an order that big jobs pay for, and savings that rest on jobs the replay gets wrong.
- If the answer speaks only of fixes that need no new GPUs, only those count.
- If the answer is more GPUs, another number of GPUs does not count. It also changes if a fix with no new GPUs reaches the "enough" share, because the app would then name that fix.

It says one of three things. "This answer holds up at every guess we tried.", then the guesses. "This answer changes if ...", with the guess, the value and the fix that wins there, and both guesses if it takes two. "No guess affects this answer.", only when nothing replayed rests on a guess. If the answer names no fix, or the result was saved before this, it says nothing.

**Measure this first.** Only when the answer changes, right under the line. It names the guess that changes the answer and how to measure it. For the slowdown: run two typical small jobs alone, then together on one GPU, and compare how long they take. For the share of jobs: record GPU use and peak GPU memory, and count the one-GPU jobs that could share. For idle time: record GPU use, and add up the GPU time held by jobs at 0%. With more than one guess, it says so and names each. One that changes the answer on its own comes before any that only does so together with another. Recording GPU use is asked for once. It never says that measuring will settle the answer.

**Save the forecast.** A button on the page and `gpuggs diagnose --save-forecast FILE.json` save a small JSON file: the date, the version, the settings and prices, the guesses, the main answer, the predicted waits at every guess, whether the answer held up, and the log's fingerprint, so a later log can be told apart. No user names, job names, file name or jobs. It stays on the person's computer. The command line reads the date, and the page passes it in. Beside the button: "Save this before you change anything, so you can compare it later." There is no comparison yet.

It never says proven or safe. It covers only the guesses tried, and says so. With GPU use in the log, it also says that the share of jobs that would share was not varied. If the answer, or the fix that wins after a change, is smallest jobs first, it says where the run times came from, earlier jobs or time limits, and that they were not varied. If they were guessed and nothing else was, the line is "No other guess affects this answer."

## Claims the product must not make
That it predicts purchase returns, finds the optimal purchase, or is validated for capacity changes. Public data had only 9 clean capacity changes, too few to test that.
