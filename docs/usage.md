# GPuggs

Under what future demand does buying, renting, rescheduling or optimizing GPUs become worthwhile?

GPuggs simulates a shared GPU pool and compares those options. It is under construction.

**Working now:** the queue engine in `src/gpuggs`, tested against queueing theory, an independent reference simulator and 251 recorded windows from the public Helios trace.

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e '.[dev]'
    pytest -q
    python studies/helios/run.py

## How well does the engine reproduce real waits?

Given the arrivals that really happened, over 251 four-week windows from 73 pools:

| Method | Information used | Typical miss in mean wait | Within 2x |
| --- | --- | --- | --- |
| Backfill, true runtimes | hindsight | 1.17x | 82% |
| Backfill, estimates from each user's history | at submission | 1.29x | 68% |
| First come, first served | at submission | 1.97x | 51% |
| Predict zero wait | none | 8.73x | 16% |

This tests the queue model, not forecasting: real future arrivals are unknown when a decision is made. The worst window for estimate-based backfill missed by 328x. All windows are in `studies/helios/results/windows.csv`.

## Limits

One pool of identical GPUs. No priorities, node placement, preemption or GPU sharing.

Helios data: Hu et al., SC 2021, CC BY 4.0. Code: Apache-2.0.
