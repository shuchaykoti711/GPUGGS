# G-PUGGs

Open-source GPU economics simulator. Python engine plus a static web app that runs the same engine in the browser through Pyodide. Thin CLI.

- @docs/spec.md is the source of truth. If code and spec disagree, the spec wins; if the spec is wrong, fix it and note why in docs/decisions.md.
- docs/bigger-model.md is the source of truth for the AI model comparison: `modelchoice.py`, `ipw.py` and the Balancing models page.
- docs/math.md has every formula and hand-checked values.
- docs/test-cases.md has worked queue schedules.
- `reference/` holds an earlier, separate implementation and its results. Use it to check answers. Never import it.

## Already built and tested. Do not rewrite.
`src/gpuggs/`: job.py, engine.py, metrics.py, theory.py, synthetic.py, backtest.py, plus tests and the Helios study. Extend engine.py only where the spec says so, and keep every existing test passing unchanged.

## Rules
- `src/gpuggs` has zero runtime dependencies and no file, network or clock access, except `cli.py`. It must run in Pyodide.
- All economics and simulation live in Python. TypeScript only renders results and collects inputs.
- Randomness only through `random.Random(seed)`. Same inputs and seed, same output.
- Policies using true runtimes are labeled hindsight in code, results and UI.
- Never weaken or skip a test to get it passing.
- Never show an invented number. Example data in the UI is labeled as an example.
- User logs never leave the machine. No analytics, no backend, no accounts.
- Plain, short code. No em dashes in code, docs or UI text. No emojis.
- Scope is frozen to docs/spec.md and docs/bigger-model.md (the AI model comparison, approved on 28 December 2026). Put other ideas in docs/later.md.

## Repository
- README.md is short and plain. Details go in docs/usage.md.

## Commands
- Python: `pip install -e '.[dev]'`, `pytest -q` (`-n auto` runs it in parallel), `ruff check .`
- Web: `cd web && npm install && npm run dev`, `npm run build`, `npm test`
- After changing the engine, study, bridge, default scenario or `modelchoice.py`: `python web/scripts/precompute.py` (`--words` when only prices or text changed)
- CLI: `gpuggs check | run | report | diagnose`
- Backtest: `python studies/helios/run.py`. Waiting and fixes: `studies/why_waiting/run.py`, `studies/which_fix/run.py`, `studies/which_fix/orders.py`, `studies/which_fix/guesses.py`, `studies/job_cost/run.py`
