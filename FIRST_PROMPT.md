Build the GPuggs app end to end. Read CLAUDE.md, docs/spec.md, docs/math.md and docs/test-cases.md in full, then look through src/gpuggs and run the existing tests. The queue engine is finished. You are building everything on top of it.

Work through these steps in order without waiting for me between them. Commit after each one, once tests and lint pass.

1. Cloud overflow in the engine.
2. Economics: ownership cost, the four options, net benefit, overload rule.
3. Demand scenarios, replicates, induced demand, regret.
4. Web app: engine running in a Pyodide worker, example lab, decision map first, then the other three views.
5. CSV and Slurm import, backtest and reliability grade, in Python and in the web app.
6. Report export and the CLI.
7. README, docs, CI for the web app, and a GitHub Pages workflow.

How to work:
- Write tests from the spec before the code for steps 1, 2, 3 and 5. docs/math.md gives exact expected values.
- For the web app, actually run it and look at it in a browser at desktop and phone width after each view. Fix what looks wrong. Check the console for errors.
- Compare step 3 with reference/demand_map.csv as the spec describes. If results disagree, find out why before moving on.
- If something in the spec is unclear, choose the simplest reading, record it in docs/decisions.md and keep going.
- Only stop to ask me if you are blocked, or before anything leaves this machine: creating a GitHub repository, pushing, deploying or publishing a package.

When finished, tell me how to run it, what you tested, and anything that does not work or that you are unsure about. Do not claim something works unless you ran it.
