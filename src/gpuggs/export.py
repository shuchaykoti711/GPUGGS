"""Any result as JSON or CSV, with the version, the seed and the settings that repeat it."""
from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator

from . import __version__

# Too long for a table. The JSON has them: every simulated year, and every cell of a map.
BULKY = ("nets", "map")


def _rows(x: object, path: tuple[str, ...]) -> Iterator[tuple[str, str, object]]:
    """One row for each value: where it is, what it measures, the value."""
    if isinstance(x, dict):
        for key, y in x.items():
            if key not in BULKY:
                yield from _rows(y, (*path, str(key)))
    elif isinstance(x, (list, tuple)):
        for i, y in enumerate(x):
            name = next((y[k] for k in ("id", "name", "who") if isinstance(y.get(k), str)), None) if isinstance(y, dict) else None
            yield from _rows(y, (*path, name or str(i + 1)))
    else:
        yield " / ".join(path[:-1]), path[-1], "" if x is None else x


def export(tool: str, result: dict, settings: dict, seed: int | None, form: str) -> str:
    """seed is None when nothing in the result is random."""
    about = {"tool": tool, "version": __version__, "seed": seed}
    if form == "json":
        return json.dumps({**about, "settings": settings, "result": result}, indent=1, allow_nan=False) + "\n"
    out = io.StringIO()
    table = csv.writer(out, lineterminator="\n")
    table.writerow(("where", "measure", "value"))
    for key, x in about.items():
        table.writerow(("about", key, "nothing random" if x is None else x))
    # A name typed by a person must not run as a formula in a spreadsheet.
    safe = lambda c: f"'{c}" if isinstance(c, str) and c.startswith(("=", "+", "-", "@")) else c
    for name, part in (("settings", settings), ("result", result)):
        table.writerows(map(safe, row) for row in _rows(part, (name,)))
    return out.getvalue()
