# Decisions

Readings chosen where the spec left room, newest section last.

## Cloud overflow
- All jobs overdue at an instant leave together, then the policy runs once more. A second overdue job does not get to start locally because the first one left. `reference/overflow.c` does the same.
- `Summary.allocation` counts only work done on owned GPUs, since cloud work does not occupy the pool.
- `reference/overflow.c` does not rerun the policy at the instant the head leaves. The spec asks for it, so the engine does.
- `pytest-xdist` is a dev dependency so the suite can run in parallel with `pytest -q -n auto`.
