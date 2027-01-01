# Decisions

Readings chosen where the spec left room, newest section last.

## Cloud overflow
- All jobs overdue at an instant leave together, then the policy runs once more. A second overdue job does not get to start locally because the first one left. `reference/overflow.c` does the same.
- `Summary.allocation` counts only work done on owned GPUs, since cloud work does not occupy the pool.
- `reference/overflow.c` does not rerun the policy at the instant the head leaves. The spec asks for it, so the engine does.
- `pytest-xdist` is a dev dependency so the suite can run in parallel with `pytest -q -n auto`.

## Economics
- `Option.physics` names what the simulation depends on. Two options that differ only in money share one simulation.
- Rented jobs pay the per-job fee once each. Start-up time is not billed.
- Ties for best go to the option listed first, and keep is always first, so a tie never recommends spending money.

## Demand
- **Spec changed.** The first build copied synthetic jobs with a 12 hour shift, as written. Waits matched `reference/demand_map.csv` up to today's demand but were 1.40x too high at +25% and about 1.6x at +50%. Copies share a runtime and arrive close together, so work comes in clusters. Queue theory puts the inflation at E[n^2] / E[n] for n copies per job: 1.40 at +25% and 1.67 at +50%, which is what we saw. Synthetic extra jobs are now independent draws, nested the same way. All stable rows then agree within 20% (or 0.05 h for waits near zero).
- Imported logs keep shifted copies, because the spec asks for them and there is no reference to settle it. Real growth may be somewhere between: users do submit similar jobs together. The app and report state the direction of the bias.
- A copy shifted past either end of the simulated period wraps around, so no load is lost at the edges.
- At an expected load of 1 or more without cloud, nothing is simulated: the queue never settles, and any wait would only reflect the length of the run. The option is marked as unable to carry the demand.
- Load for the 95% rule is GPU-hours of scored jobs run locally over GPU-hours available in the 12 scored months, averaged over replicates. By this rule "Rent after 24 h" fails at +100% in the example lab (97%), although its waits stay bounded by the limit.
- Regret is measured against the best option in each scenario, even one that fails in other scenarios.
- With an overloaded pool, options are ranked by cash + v x turnaround hours. This equals ranking by net benefit, because the baseline cancels.
- A month is 730 hours.

## Induced demand
- The limit is 3 times external demand. Bisection uses the first 10 replicates and stops within 0.01 of the answer. Results then use every replicate.
- It is skipped where the current pool cannot carry the demand, since there is no settled turnaround to respond to.
- The marginal GPU view never includes it.

## Web app
- Pyodide is served from the app's own files (about 13 MB), so nothing loads from another site.
- `web/scripts/precompute.py` writes the example results and all of the example's simulations. They are committed, and a Python test fails if they no longer match the engine. Returning to the example therefore never simulates.
- Results use only replicates finished for every option and scenario, so a partial run never compares options on different samples.
- At most 8 options besides keep, one per validated color. An option keeps its color when others are removed.
- Hatching marks overloaded cells. On phones the column note is dropped and the legend explains the hatching.

## Import and reliability
- Rows whose GPU-hours cannot be read count as average rows in the 10% rule. Jobs larger than the pool count as unusable.
- Without start times, history estimates assume each job started when it was submitted. The log is graded Not supported anyway.
- The first 28 days are skipped only when the pool runs backfill and some estimates come from history.
- Weeks are counted from midnight before the first job to midnight after the last, so a 28 day log has 4 weeks. Under 1 week is refused. From 1 to 3 weeks, results are exploration only.
- With no dollar advice, dollar views are hidden until the person chooses to explore.
- User names become short hashes. A hash of a guessable name can be guessed, so this keeps names out of view rather than making the log anonymous. Nothing about users appears in reports.
- Limits: 200 MB and 1,000,000 rows.
- Rows dropped from other Slurm partitions do not count against the chosen one. Rows whose partition cannot be read count against every one.

## Sharing work in the browser
- On a computer with 4 or more cores, up to 3 extra engines share the simulations. Each does whole replicates, or one induced demand solve, so results are identical to one engine. A test checks this.
- Phones use one engine to save memory, and so do logs over 50 MB, because every engine holds its own copy.
- With induced demand on, nothing is shown until every response is solved. Earlier numbers would leave the effect out.

## Opening page and name
- The owner asked for an opening page and a friendlier screen, so the app no longer starts on the results. The spec changed to match.
- At the owner's request the interface has no questions, uses short punchy wording and is always dark. The HTML report is dark on screen and light on paper.
- The app shows the name G-PUGGs. The package, the command line and the repository keep their names.
- The owner asked to remove the usual signs of generated interfaces. The hero with two buttons, the numbered steps, the polka-dot card, the pills and the row of figures are gone. The map is drawn as regions.
- The How it works text states what the code does with its real numbers. When a rule or default changes, change `web/src/guide.tsx` too. The short version on the opening page is in `web/src/how.tsx`. Numbers in its pictures come from `web/scripts/how.py`, and a test checks them. It is split into chapters with the details folded, because the long page was overwhelming.
- Sofia Sans is under the SIL Open Font License. The license ships as `font-license.txt`.
- The pug is drawn for this project in `web/src/pug.tsx`. `web/src/assets/icon.svg` is a copy of its head.

## Saved pools
- The owner found the app too much like a calculator and asked for saved data. It is now a workspace of pools with history. The spec changed to match, and the sentence to fill in is gone.
- The owner does not want to collect anyone's data. Storage is therefore the browser's database on the person's computer, with no server or accounts. The cost is that pools do not follow a person to another browser, so there is a backup file.
- `web/index.html` limits connections to the app's own address. A mistake in the code then cannot send a log elsewhere.
- The raw log is stored with its pool, since the app must read it again after a reload. User names in it are only hashed in memory. It is deleted with the pool and left out of backups.
- Simulations are saved after every batch of 10 replicates, so leaving a pool early loses little. They are reused only by the engine build that made them.

## Overload wording
- The spec said a queue keeps growing from 95% load. That is wrong: below 100% it settles, though slowly and at very long waits. Runs of the default workload on 8 GPUs gave average waits of 62 h over 1 year and 65 h over 8 years at 95%, and 125 h and 369 h at 100%. There are now three levels, and 95% is described as a safety margin.
- A load that would round up to 95% or 100% is written as under 95% or under 100%, so rounding never shows the wrong level.

## Assumed speedup
- The default optimize option (80 hours for 1.2x on every job) is a guess nobody entered, and it often wins. That is the biggest risk to trust. The headline, the pool list, history and the report now say what it assumes.

## Examples and replay
- The owner asked for examples a person without data or GPU knowledge can watch. Inputs are in `web/examples.json`, results are made by `web/scripts/precompute.py`, and a test compares them with the engine.
- The replay shows replicate 0 at today's demand, in the scored week whose average wait is closest to the average of all weeks. A pool asked for 100% or more has no such week, so it is shown from empty.
- Which GPU a job gets is chosen by the app, lowest free one first. GPUs are identical in the engine.
- The replay leaves out induced demand.
- The link "Don't have any data?" is the one question in the interface, at the owner's request.

## Launch fixes
- The default purchase price is an estimate and says so. On 28 December 2026 Supermicro's own store listed the H100 PCIe 80GB at $27,295.40, out of stock. Optdex asked $38,995 with low stock, and SPW Industrial $73,335.87 in stock. NVIDIA publishes no price. $33,000 is about midway between the first two. The earlier $35,989 was a Newegg listing seen only through a third party, and Newegg's search that day showed no H100 listing to check it against. One seller found in search now forwards to another site, so it was left out. No current price for a complete PCIe server could be confirmed either, so the default is for the card only.
- The $2.89 rental price is on Runpod's pricing page. Hyperstack's page says $2.70. Neither was checked for live stock. Running cost, resale and discount rate are assumptions.
- The table of other prices redoes the money only, for half to double the price, and matches a full run with that price.
- The comparison with `reference/` keeps the prices that study used, now written in the test.
- A new pool of 16 GPUs took 7.2 s to show a result on a 10-core laptop, because the first batch was 10 replicates. The app now shows 2 replicates first, labeled as rough, and does not save them.
- The tab called Receipts is now Accuracy.

## AI model comparison
- The owner approved this second mode on 28 December 2026. The specification is in bigger-model.md.
- Every value, cost, energy and range in the built-in example was compared with Table 23 of the PDF of arXiv 2610.30858v2, revised 2 November 2026. All matched. The paper gives energy in MJ rounded to 1 kJ.
- The solver uses exact fractions in place of the tolerances in the reference code. The owner found a case where the reference returns $10.50 and calls it the best, because it takes 0.99999995 of a task for a whole one and stops searching. The right answer is $10.98. It is a required test.
- Numbers typed as decimals are read as those decimals, so 0.1 is one tenth.
- "The answer" is the set of models that get tasks. A mix that shifts from 60/40 to 50/50 is the same answer.
- The answer line names the nearest limit that changes it. A limit with room to spare matters when it shrinks, a used-up one when it grows.
- IPW's exporter adds up energy and cost over the tasks that have them, so a total can cover only some tasks. Dividing the total by the average it also writes gives the count. When tasks are missing, the field is left blank with a note.
- IPW measures each task's energy as the whole device's meter between the task's start and end. When tasks overlap, energy is counted more than once, as time is. So the importer leaves energy blank when tasks overlapped, or when the file does not say, and nothing is recommended on energy until a corrected figure is entered. `ipw bench` totals for the whole run do not have this problem and are used.
- A reading of 0 joules, for the run or for any one task, is treated as a failed meter and energy is left blank. A cost of $0 is left blank too, because it usually means the model had no price. The first version took both at face value, which made such a model look free to run.
- When a file has GPU energy but no CPU energy, energy is left blank, and the GPU figure is given in the note.
- The files in `tests/ipw` came from IPW's own exporter at commit 4f2a441. Its package loads every client, so `make.py` loads only the two files it needs. `profile.json` was typed from the keys in their source.
- The $50 an hour for typed-in models is a placeholder, and the page says to replace it.
- The first version tried every corner point for every small problem, thousands of times per change. An exact simplex in whole numbers now finds the best corner in a few steps, and every corner is still checked when several mixes are equally good, so ties come out as before. Results matched the old solver on 2,300 random inputs. Six rival models with four limits went from 0.8 to 1.4 s down to about 0.15 s.
- The search for whole tasks stops after 200 steps instead of 50. At 96.999 MJ the example needs 55 to prove its answer.
- A limit runs out when the whole tasks, or the split ones, use all of it. At 200 MJ the whole tasks use 199.897, and nothing useful fits in the rest.
- A range is shown for the actual gain when either search stopped without proof.
- The page keeps its numbers for as long as the browser tab is open, so visiting a pool and coming back does not lose them. A new tab starts on the example.
- The page title is a question, as bigger-model.md asks. It is the second exception to having none.

## Cloud limits, cutoff and measured speedup
- The backtest compared an average over replayed jobs with one over all recorded jobs. When a job was larger than the pool the two covered different jobs. Both now cover the replayed ones and the rest are counted. Helios has none, so its results are the same to the byte.
- A changed cutoff only changes what is recommended. Overload stays at 95%, because that is about whether today's wait is a steady baseline, not about taste.
- The new inputs are optional and left out when unused, so `schema_version` stays 1, old files work and old results are unchanged.
- The app names the two demand levels the answer changes between, and no exact point. Waits grow faster and faster near full load, so a guess in between would be wrong.
- The app shows whole tasks first for models. Split tasks give the map and switching points only.

## New address and saved comparisons
- The app moved to gpuggs.pages.dev so the address does not carry a personal account name. GitHub Pages keeps running, because old links and saved pools live there. It shows a notice with the new address.
- Browsers keep storage per address, so nothing can be moved for people. Back up and Restore is the way across.
- **Changed:** the model comparison is now kept in the browser, not only the tab. Only what someone edited is saved. A link or example never replaces it without a yes.
- The opening page asks two questions, one for each tool, at the owner's request.
- Sources were checked against each paper and repository on 28 December 2026.

## Clearer answers
- **Changed:** answers name energy as "119 kWh (430 MJ)". Three tests that held the old wording now hold the new one.
- **Changed:** the AI models page opens on 200 MJ, where the choice is close. At 500 MJ energy never runs out.
- The action and what it assumes are written in Python, like the rest of the answer. A speedup that was not measured is called a guess. The value of an hour is called a guess too, unless every value tried gives the same answer.
- "Two ways to rank them" replaces "Three" when no model has a value per machine-hour, because that column is hidden.
- The paper measures GPU, CPU and memory (DRAM) energy, and says facility overhead was not metered. It does not use the word cooling. Cooling is part of facility overhead, so the page names it as an example.
- 23 of 32 is the judge's agreement with experts on GLM 5.2's work, win or tie against loss. The page says it was GLM 5.2.
- A new visitor starts with Traffic jam in the sidebar. It is fetched after the page draws, so first paint does not wait for it.
- One Helios claim was left out. In Venus/vcvGl on 2020-08-28, 806 jobs needed at least 40 of 160 GPUs and 99% started within a minute, as claimed. But 40 GPUs were free 1.3% of the time, not 0.4%.

## Which model should you run
- **Same plan:** tiny moves that only fill leftover time do not count as a new plan. Without this, a job could ask for more testing over a gain of less than one answer.
- **Testing more than the job:** when settling it would take about as many prompts as there are tasks, the page says to go ahead. The request only set a limit of 2,000 prompts each.
- **Energy needs seconds too.** Watts alone do not give energy, so an energy limit asks for watts and seconds.
- **A tie counts as "just use it"** when one model is faster or cheaper. More testing at the same score would never settle it. With fewer than 20 prompts the next step is still to test more.
- The plan says why the top scorer does not get everything, such as "There is not enough time to use Big for all of it." Without it, sending work to the lower scorer looks like a mistake.
- The CSV reader refuses the same prompt twice for one model. Counting repeats as new prompts would make the range too narrow. Prompts are used to match rows and then dropped.
- The model test is kept apart from the AI model comparison, and is in the backup file. Backups made before it still open.
- The last column of What would change the answer was cut off at 1,040 px. Its cells now wrap, and on phones each row becomes a short list. The table under What limits you does the same.

## Why we wait and which fix
- **Exact time limits are not a ceiling.** They made waiting longer in 25 of 100 Helios periods, because long limits leave gaps that other jobs fill. The page says a gain is the most you could get, and shows a loss when there is one.
- **Idle jobs without GPU use** are drawn from jobs over 2 hours and cut to 2 hours until the target share is won back. A job that would overshoot the target is skipped. It is repeated 20 times and the range is shown.
- Counting starts at the first job end, since an export may leave out jobs that began before its first day. Before that, free GPUs cannot be trusted.
- Jobs under 5% GPU use count as held but idle. That line is ours. The Princeton paper uses 5% for average SM use.
- A fix has to cut waiting by 5% to lead the answer. Below that the page says no fix helps much.
- Jobs still running when the log was made are left out and counted. Free GPUs near the end may be overstated, and the page says so.
- The example logs were made by the same simulator, so they match the replay exactly. The page says so.
- Jobstats is GPL. Its summary format was read from its documentation and source, and the reader is our own code.
- The diagnosis runs beside the simulation in the same worker, one replay at a time, so a changed setting stops it at once.

## Launch
- **New queue rules** are a number for each job, in `RANKS`. The shortest-first rule already worked that way, so it became the first entry and its results did not change.
- **CSV is one long table** of where, measure and value. Every page has different results, and one shape reads the same everywhere.
- **Startup lab** has made-up numbers. Renting beats backfill there by about 8% at $5 an hour, so backfill leads by the 90% rule and renting is named second.
- With `start` and `end` but no run time, a job without an end counts as still running. Its size is unknown, so it counts as an average job when deciding if too much of the log is missing.

## Costs and names
- **Staff hours** are guesses, chosen by hand, and the page says so. The rate is the $100 already used for faster code.
- **Cost never triggers a replay.** The waiting saved is worked out once, and a new price only changes the money.
- **A price per prompt wins over watts** when both are entered, so an API is never charged twice.
- **The 4-GPU example** is a pool with 5% more work than it can do. That is what makes jobs wait for days, and stopping idle jobs brings it back under.
- **AI Model Economics is now Balancing models.** Addresses, saved comparisons and files keep their old names inside, so they still open.

## One answer everywhere
- **The cheapest fix that gets 90% of the best gain leads.** Before, Startup lab said to rent for $1,867 a month when backfill got nearly the same. The 90% is a judgment, so it can be changed.
- **Backfill costs staff time everywhere.** Overview said $0 and Which fix said $126. Both now use the same hours, kept in the scenario. Its net gain fell by $126 a month in Traffic jam, Blocked line and Startup lab.
- **The list of pools repeats Which fix** when that names a fix with no new hardware. It used to say Buy 4 more GPUs for the 4-GPU example, while Which fix said to stop idle jobs.
- When no such fix gets 90%, Which fix now leads with more GPUs instead of the best of the smaller fixes.
- What would change the answer, break-even prices and the safest option still go by gain alone. The rule would make them hard to follow, and the page says so.

## Job order and the cost of one job
- **Smallest jobs first never leads when big jobs would wait over 25% longer.** On the Helios logs they waited 90% longer. The average alone would hide that.
- **Its true run time row is a ceiling** and has no price, because nobody can buy it.
- **The order is looked at when a job arrives or ends,** not at the moment a job passes the 24 hours. Looking then as well changed no result by more than 1 point on the Helios logs.
- **Moving the costliest job** is tried only on days its period still covers. After the end nobody is left to wait, so it would look free.
- **Auctions, markets and credits** (Themis, Shockwave) are left out. Users would have to bid, or the lab would need a new scheduler, and a log cannot show how people would act.
- **ServerFilling-SRPT** is left out. It is proven best for heavily loaded queues under its assumptions, but it pauses running jobs, and most labs do not.
- **Learned schedulers** are left out. They are hard to explain and easy to overfit.

## Repository
- The README was left out at first and added before launch, at the owner's request. Details are in docs/usage.md.

## Guessed speedups no longer lead (29 December 2026)
- A 1.2x speedup nobody measured was the main answer for Example lab and Animation studio. It was the cheapest option on paper only because the 1.2x was assumed. It now needs run times from before and after to lead.
- It stays in every table, marked "if you can make jobs 1.2x faster", because it can still be worth trying.
- Results saved by older builds that led with a guess show no answer in the list until they run again. History keeps what was said then.
- One measured job is enough. It is the person's own number, and the answer says how many were measured.

## Run time guesses for smallest jobs first (29 December 2026)
- Tested five simple guesses on the same Helios periods. The ones that match the GPU count gave 13 to 14% less waiting, and those that ignore it 12% less and 13% more. The app keeps the longest of the last 5 with the same GPU count.
- The study commands for job order and job cost failed on a clean run, because worker processes could not find a helper by name. Fixed. The results did not change.

## Memory check for sharing (29 December 2026)
- Jobstats keeps the most GPU memory each job had in use, not the average, so its data can answer whether two jobs fit. It was read as an average before. Only the wording was wrong.
- `gpu_mem` in a CSV is an average, so it is not used for this check. `gpu_mem_gb` is the peak.
- The two halves are now placed on real GPUs, checked against a slow second version and against the engine with nobody sharing.
- The limit of 20% of compute stays with memory data. Two jobs that each keep a GPU busy would slow each other far more than 1.2x.
- The study in `studies/which_fix` has no memory data, so its results still ignore memory.

## Committed rental (29 December 2026)
- It is an option of its own kind, simulated like bought GPUs and priced for every hour of the month. Scenarios without one give the same results as before.
- The rented GPUs are taken to be as fast as the pool's own and to join it. Networking between a cloud and a local cluster is not modeled.
- The percentage compares two prices only. The table next to it says what the commitment does to waiting. Fees per job are left out of the percentage.
- The length does not change the monthly cost. It sets the total that is owed.

## One main answer (29 December 2026)
- Full house said "Buy 8 more GPUs" on the overview and "3 more GPUs" on Which fix. Both meant more GPUs, but Which fix only tries 5% and 10%. Now the home page, a pool's first page, the overview and Which fix all state the same answer, and Which fix gives what the replay found on the line below.
- A fix with no new hardware from the log still comes first. If there is none, the dollar comparison decides.
- A test goes through every example and compares them.

## Interface parts from OpenUI (29 December 2026)
- Tables, buttons, notices, checkboxes, radio buttons, fields, dropdowns, tabs and folding sections use OpenUI's React components, at the owner's request. Only these were copied, with the license, because the full package adds more than 300 others.
- The components are unchanged. `web/src/theme.css` gives them this app's colors, and turns their shadows off.
- The decision map, charts, sliders, file pickers and text links are still the app's own.
- A folded section stays in the page while closed, so nothing typed in it is lost. Tabs still change the address, so Back and reload work.

## Full width (29 December 2026)
- Pages stopped at 1,040 px and left the right side of a wide screen empty. They now use up to 1,760 px, and things that belong together sit side by side, such as the answer and its map. Below 1,360 px the order is as before.
- A Slurm log can have jobs with no partition name next to named ones. Picking the unnamed one was refused. It now works.

## A second cluster, and Slurm-style order (29 December 2026)
- Arrival order with backfill held up on CC-IN2P3. A Slurm-style order did not pass the rule set beforehand, so it stays out of the app. Its code is in `studies/slurm_order/`, not in the package.

## Faster first page (29 December 2026)
- `web/vite.config.ts` writes the menu, the opening words and the styles into `index.html`, from the same components the app uses. `web/src/handover.ts` swaps in the app when it is ready.
- The chart library loads with the first chart. The simulator and the second example wait for the example behind the main button.

## Fixes before launch (29 December 2026)
- **Fixes are ranked by total time, not waiting.** Sharing could shorten the queue, make every job finish later, and still win. The spec ranked by waiting, and was changed.
- **Idle jobs and sharing are not ranked without GPU use in the log.** The guess decided the answer: at 50% sharing led, at 10% stopping idle jobs did. The ranges are guesses too.
- **The study in `studies/which_fix` got a total time column.** By waiting, sharing 75% of one-GPU jobs at 1.2x came after 10% more GPUs. By total time it comes after perfect time limits. The numbers published before are unchanged beside it.
- **The wait that 95 in 100 jobs were under uses the middle draw.** One unlucky draw out of ten moved the average of it from 1.1 to 3.1 hours on a test log while total waiting fell.
- **A match over all jobs is not enough.** On Helios, 22 of 60 windows that passed had one kind of job off by more than 2x.
- **`duration` in a CSV is not read as seconds.** Only names that say seconds are.
- **Saved results keep the engine they came from.** An unchanged example takes the result that ships with the app. Others are worked out again, and the old answer is not shown meanwhile.
- **Reports wait for the open pool.** A quick click on the Report tab saved the report of the default example, because the engine did not hold the pool yet.
- **The report leads with the same fix as the page.** For Idle GPUs the page said to stop idle jobs and the report said to buy 4 GPUs.
- **Two answers may name different numbers of GPUs, and both now say why.** For Full house the page says buy 8 and `gpuggs diagnose` said 3 more would help most. Both sums are right. `diagnose` replays the log with 5% and 10% more GPUs, 2 and 3 here, and compares time. The page compares buying 2, 4 and 8 in dollars.
- **A closed pipe is not an error.** `gpuggs diagnose ... | head -3` stops quietly, with exit code 141 like other tools.

## Does the answer hold up (31 December 2026)
- Checking how well an answer holds up was looked at as the main product, and stopped. The same day the owner approved a small version of it as a feature of Which fix. The rules are in section 13 of the spec. Nothing else was added to the scope.
- Before the first code change all tests passed: 819 in Python, 59 in the web app, the linter and the type check.
- **The answer and its costs use the same prices.** With `--enough` or someone's own prices, the command line and the saved reports still opened with the answer at the default prices, above costs at the new ones. The page was right. Fixed in a commit of its own, with a test that fails without it.

## Calmer pages (31 December 2026)
- The owner found the pages overwhelming. The details are folded, and no rule or number changed.
- One layout on every page felt repetitive, and the home page hid most features. So the home page keeps its first design, with every feature in a rack where the list of tools was, and each other page has the layout that suits it: a list beside the chosen example, an article for research, a form beside its answer for Pick a model, the map first for Balancing models.
- What keeps someone from misreading an answer stays open: the assumption, whether it holds up, what was not compared, and the warning before sharing GPUs.
