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
