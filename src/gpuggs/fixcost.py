"""What each fix costs a month. GPUs use the ownership formula. Other fixes cost staff time, and the hours are guesses."""
from __future__ import annotations

from math import isfinite

from .economics import engineering_cost, ownership_cost
from .importer import ImportProblem
from .scenario import DEFAULT

OWNERSHIP = DEFAULT["ownership"]
WAGE = next(o["wage"] for o in DEFAULT["options"] if o["kind"] == "optimize")
# Guesses, not measurements: staff hours to set a fix up once, and hours a month to keep it going.
HOURS = {"backfill": (8, 1), "limits": (16, 4), "idle": (24, 8), "share": (40, 8)}
HELPS = .05     # a smaller drop in waiting is not worth naming


def _number(x: object, what: str, high: float, low: float = 0) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x) or not low <= x <= high:
        raise ImportProblem(f"{what} must be a number from {low:g} to {high:g}.")
    return x


def _count(x: float, unit: str) -> str:
    return f"{x:g} {unit}{'' if x == 1 else 's'}"


def cost(rows: list[dict], prices: dict | None = None) -> dict:
    """rows are the ranked fixes. prices may hold ownership, wage and hours by fix. What is left out keeps its default."""
    prices = prices or {}
    own, wage = prices.get("ownership") or OWNERSHIP, prices.get("wage")
    wage = WAGE if wage is None else _number(wage, "The hourly rate", 1e5)
    hours = dict(HOURS)
    for key, pair in (prices.get("hours") or {}).items():
        if key not in HOURS or not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ImportProblem(f"Unknown staff hours for {key!r}.")
        hours[key] = tuple(_number(x, "Staff hours", 1e5) for x in pair)
    rate, years = own["discount_rate"], own["years"]
    gpu = ownership_cost(own["price"], own["price"] * own["resale_share"], own["yearly_cost"], rate, years)
    out = []
    for r in rows:
        if r["gpus"]:
            n = r["add"]
            month, covers = n * gpu, f"{n} GPUs at ${gpu:,.0f} a month each" if n > 1 else f"1 GPU at ${gpu:,.0f} a month"
        else:
            once, each = hours[r["id"]]
            month = engineering_cost(once, wage, rate, years) + each * wage
            covers = f"{_count(once, 'hour')} to set up and {_count(each, 'hour')} a month. No new hardware"
        out.append({"id": r["id"], "name": r["name"], "cut": r["cut"], "drop": r["words"], "month": month, "covers": covers})
    helps = [r for r in out if r["cut"] >= HELPS]
    line, step = "No change here cuts waiting by 5% or more.", "Fix nothing yet. Look at job order, priorities and user limits first."
    if helps:
        cheap, big = min(helps, key=lambda r: r["month"]), max(helps, key=lambda r: r["cut"])
        line = (f"Cheapest fix that helps: {cheap['name']}, about ${cheap['month']:,.0f} a month for "
                f"{cheap['drop']} waiting. Biggest drop: "
                + ("the same one." if big is cheap else f"{big['name']}, {big['drop']}, about ${big['month']:,.0f} a month."))
        step = (f"Try the cheapest one first: {cheap['name'][0].lower()}{cheap['name'][1:]}. After a month, load a new log and see "
                "if waiting really fell." if cheap["id"] in HOURS else
                "Compare buying with renting and faster code before you decide.")
    note = (f"Staff time is ${wage:,.0f} an hour. The hours are a guess. Setup is spread over {_count(years, 'year')}, "
            "like a GPU's price.")
    return {
        "rows": out, "line": line, "next": step, "wage": wage, "hours": {k: list(x) for k, x in hours.items()}, "ownership": own,
        "note": note if any(r["id"] in HOURS for r in out) else "",
    }
