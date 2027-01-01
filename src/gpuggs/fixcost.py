"""What each fix costs a month. GPUs use the ownership formula. Other fixes cost staff time, and the hours are guesses."""
from __future__ import annotations

from math import isfinite

from . import economics
from .economics import ENOUGH, STAFF_HOURS, leading, ownership_cost, staff_cost, staff_prices
from .importer import ImportProblem
from .scenario import DEFAULT

OWNERSHIP = DEFAULT["ownership"]
HOURS, WAGE = STAFF_HOURS, economics.WAGE
HELPS = .05     # a smaller drop in waiting is not worth naming
DOING = {
    "idle": "stopping idle jobs", "share": "letting small jobs share a GPU", "limits": "better time limits",
    "backfill": "backfill", "small": "putting the smallest jobs first",
}
# How much of one drop in waiting another is, in words. Each goes up to the number beside it.
PARTS = ((.15, "a small part of"), (.29, "about a quarter of"), (.42, "about a third of"), (.59, "about half of"),
         (.71, "about two thirds of"), (.87, "most of"))


def gain(r: dict) -> float:
    """Waiting saved less running added, as a share of today's waiting. Results from older builds only have the first."""
    return r.get("gain", r["cut"])


def _count(x: float, unit: str) -> str:
    return f"{x:g} {unit}{'' if x == 1 else 's'}"


def _longer(big: dict) -> str:
    before, after = big["big_before"], big["big_after"]
    return f"{after / before - 1:.0%} longer" if before else "longer"


def _runs(r: dict) -> str:
    """What is left of the gain when a fix makes jobs run longer."""
    if r.get("run_h", 0) < .5:
        return ""
    return f" Shared jobs run longer, so counting that the gain is {gain(r):.0%} of today's waiting."


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _answer(rows: list[dict], lead: dict | None, big: dict | None, guessed: bool = False) -> tuple[str, dict | None, bool]:
    """The headline: the leading fix next to what 5% more GPUs would do, then the biggest drop if that is another one.

    Also the fix it names, if any, and whether it speaks only of fixes that need no new GPUs.
    """
    if rows and all(r.get("weak") for r in rows if gain(r) >= HELPS) and any(gain(r) >= HELPS for r in rows):
        return ("No fix can be the main answer here. Most of what each one saves comes from jobs that the replay gets wrong.",
                None, False)
    rows = [r for r in rows if not r.get("weak")]
    free = lead or next((r for r in rows if r["id"] in DOING), None)
    bought = min((r for r in rows if r["gpus"]), key=lambda r: r["id"], default=None)
    name = bought and bought["name"]
    late = next((r for r in rows if r.get("later") and r["cut"] >= HELPS and r["cut"] > (free["cut"] if free else 0)), None)
    late = f" {late['name']}: waiting falls by {late['cut']:.0%}, but jobs finish later overall." if late else ""
    if not free or gain(free) < HELPS:
        words = f"No fix {'that your log can measure' if guessed else 'here'} would shorten the queue much without new GPUs."
        if bought and bought["cut"] >= HELPS:
            return f"{words} {name} would cut waiting by about {bought['cut']:.0%}.{late}", bought, False
        return words + late, None, False
    doing, few = DOING[free["id"]], f"{'at most ' if free.get('ceiling') else ''}about {free['cut']:.0%}"
    first = lead and big and big["id"] != lead["id"]
    pays = lambda r: f" But big jobs would wait {_longer(r['big'])}." if r.get("harm") else ""
    most = f"{_capital(doing)} {'gets most of the benefit' if first else 'would help most'}"
    after = _runs(free) + pays(free)
    if first:
        after = _runs(free) + f" {big['name']} would do more, {big['words']}, for about ${big['month']:,.0f} a month.{pays(big)}"
    after += late
    # A fix that is named without leading, such as a ceiling, is only the first of those without new GPUs.
    named = free, free is not lead
    if not bought:
        return f"{most} here. Waiting falls by {few}.{after}", *named
    if bought["cut"] < HELPS:
        return f"{most} here. Waiting falls by {few}. {name} would hardly change it.{after}", *named
    ratio = gain(free) / bought["cut"]
    part = next((words for top, words in PARTS if ratio < top), None)
    if part and not lead and big and big["gpus"]:
        return (f"{big['name']} would help most of the fixes tried here, and no larger number was tried. Waiting falls by about "
                f"{big['cut']:.0%}. Of the fixes that need no new GPUs, "
                f"{doing} would help most, {few} less.{_runs(free)}{pays(free)}{late}"), big, False
    if part:
        return (f"Of the fixes that need no new GPUs, {doing} would help most. Waiting falls by {few}, "
                f"{part} what {name} would do.{after}"), free, True
    return f"{most} here. Waiting falls by {few}, {'about what' if ratio < 1.15 else 'more than'} {name} would do.{after}", *named


def _either(words: list[str]) -> str:
    return " or ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


_times = lambda xs: _either([f"{x:g}x" for x in xs])
_parts = lambda xs: _either([f"{round(100 * x, 2):g}%" for x in xs])


def _guesses(rows: list[dict]) -> list[dict]:
    """Each replay that rests on a guess: the fix, its gain, and the guesses by name. Every one is a fix replayed alone."""
    out = []
    for r in rows:
        for end in r["ends"] if r.get("guess") else [r]:
            at = {} if end is r else {r["id"]: end["at"]}
            if r["id"] == "share":
                out += [x | {"id": "share", "at": at | {"slower": x["slower"]}} for x in end["slowed"]]
            elif at:
                out.append(end | {"at": at})
    return out


def _split(cells: list[dict], every: list[dict]) -> tuple[list, list, list]:
    """Guesses about sharing: the shares that do it at any slowdown, the slowdowns that do it at any share, and then the pairs
    (share, slowdowns) that only do it together."""
    all_of = lambda key: list(dict.fromkeys(x.get(key) for x in every if "slower" in x))
    bad, shares, times = {(x.get("share"), x["slower"]) for x in cells if "slower" in x}, all_of("share"), all_of("slower")
    whole = [s for s in shares if s is not None and all((s, t) in bad for t in times)]
    slow = [t for t in times if all((s, t) in bad for s in shares) and any(s not in whole for s in shares)]
    pairs = [(s, [t for t in times if (s, t) in bad and t not in slow]) for s in shares if s not in whole]
    return whole, slow, [(s, both) for s, both in pairs if both]


def _where(cells: list[dict], every: list[dict]) -> str:
    """The guesses in cells, in words. One guess is named alone when the other one makes no difference."""
    if "idle" in cells[0]:
        return f"idle jobs hold {_parts([x['idle'] for x in cells])} of GPU time"
    whole, slow, pairs = _split(cells, every)
    return ", or if ".join([*([f"{_parts(whole)} of one-GPU jobs share"] if whole else []),
                            *([f"shared jobs run {_times(slow)} as long"] if slow else []),
                            *(f"{_parts([s])} of one-GPU jobs share and run {_times(both)} as long" for s, both in pairs)])


ABOUT = {"idle": "how much GPU time idle jobs hold", "share": "how many small jobs would share",
         "slower": "how much sharing slows jobs"}
COUNT = {"idle": "add up the GPU time held by jobs at 0%", "share": "count the one-GPU jobs that could share"}      # one record
RUN = "run two typical small jobs alone, then together on one GPU, and compare how long they take"


def _measure(cells: list[dict], every: list[dict]) -> str:
    """Which guess to measure, and how. One that changes the answer on its own comes before any that needs another."""
    whole, slow, pairs = _split(cells, every)
    alone = [k for k, x in (("idle", any("idle" in x for x in cells)), ("share", whole), ("slower", slow)) if x]
    joint = [k for k in ("share", "slower") if pairs and k not in alone]
    steps: list[list[str]] = []                 # guesses next to each other that one record answers are one step
    for k in (order := alone + joint):
        if k in COUNT and steps and steps[-1][0] in COUNT:
            steps[-1].append(k)
        else:
            steps.append([k])
    said, recorded = [], False
    for step in steps:
        if step == ["slower"]:
            said.append(RUN)
            continue
        counts = [COUNT[k] for k in step]
        record = "record GPU use" + (" and peak GPU memory" if "share" in order else "")
        parts = counts if recorded else [record, *counts]
        said.append(f"{', '.join(parts[:-1])}, and {parts[-1]}" if len(parts) > 1 else f"{parts[0]} from the same record")
        recorded = True
    how = f"Measure this first: {'. Then '.join(said)}."
    if len(order) == 1:
        return how
    names = lambda ks: f"{', '.join(ABOUT[k] for k in ks[:-1])}, and {ABOUT[ks[-1]]}" if len(ks) > 1 else ABOUT[ks[0]]
    if not alone:
        return f"It takes two guesses together to change it: {names(joint)}. {how}"
    parts = ["More than one guess changes it.", f"{'On its own' if len(alone) == 1 else 'Each on its own'}: {names(alone)}."]
    return " ".join([*parts, *([f"Only together with another: {names(joint)}."] if joint else []), how])


# Where the run times behind smallest jobs first came from. Neither was varied.
RUN_TIMES = {"history": "Run times were guessed too, and that guess was not varied.",
             "limits": "Run times came from the time limits, and those were not varied."}


def _holds(rows: list[dict], guesses: list[dict], named: dict, no_gpus: bool, price: dict, enough: float) -> dict:
    """Whether the fix that the answer names still wins at every guess replayed."""
    tried = _guesses(rows + guesses)
    times = next((r.get("times") for r in rows if r["id"] == "small"), None)
    if not tried:
        times = times if named["id"] == "small" else None
        return {"result": "no guess", "line": f"No {'other ' if times == 'history' else ''}guess affects this answer.",
                "note": RUN_TIMES.get(times, ""), "measure": ""}
    can = lambda r: gain(r) >= HELPS and not (r.get("ceiling") or r.get("harm") or r.get("weak"))       # be the main answer
    rests = {x["id"] for x in tried}
    fixed = {r["id"]: gain(r) for r in rows if can(r) and r["id"] not in rests and r["id"] != named["id"]
             and not (r["gpus"] and (no_gpus or named["gpus"]))}
    names = {r["id"]: r["name"] for r in rows} | DOING
    changes: dict[tuple, list[dict]] = {}       # (the fix that wins, whether the guess is about idle jobs) -> the guesses
    for x in tried:
        mine = named["id"] == x["id"]
        own = gain(x if mine else named)
        others = fixed | ({x["id"]: gain(x)} if not mine and can(x) else {})
        best = max([own, *others.values()])
        beaten = any(g >= enough * best for g in others.values()) if named["gpus"] else own < enough * best
        if own > 0 and not beaten:
            continue
        options = {k: (g, price[k]) for k, g in others.items()}
        winner = leading(options, [k for k in options if k in DOING], enough)
        changes.setdefault((winner, "idle" in x["at"]), []).append(x["at"])
    at = [x["at"] for x in tried]
    used = lambda key: list(dict.fromkeys(x[key] for x in at if key in x))
    said = [words for key, words in (("slower", f"shared jobs run {_times(used('slower'))} as long" if used("slower") else ""),
                                     ("share", f"{_parts(used('share'))} of one-GPU jobs share" if used("share") else ""),
                                     ("idle", f"idle jobs hold {_parts(used('idle'))} of GPU time" if used("idle") else "")) if words]
    note = f"Guesses tried: {'; '.join(said)}. This covers only those."
    if any(r["id"] == "share" for r in rows):
        note += " The share of jobs that would share was not varied."
    if times and "small" in (named["id"], *(winner for winner, _ in changes)):
        note += f" {RUN_TIMES[times]}"
    if not changes:
        return {"result": "holds up", "line": "This answer holds up at every guess we tried.", "note": note, "measure": ""}
    line = []
    for (winner, _), cells in changes.items():
        line.append(f"{'It also' if line else 'This answer'} changes if {_where(cells, at)}. "
                    + (f"{_capital(names[winner])} would win there." if winner else
                       f"No fix {'without new GPUs ' if no_gpus else ''}that we tried would help enough there."))
    return {"result": "changes", "line": " ".join(line), "note": note,
            "measure": _measure([x for cells in changes.values() for x in cells], at)}


def _scope(added: list[int]) -> str:
    """What the headline does not say about buying. Shown beside it."""
    if not added:
        return ""
    return (f"This replay does not say how many GPUs to buy. It compares time, not dollars, and tried at most {max(added)} more "
            f"GPU{'s' if max(added) > 1 else ''} (it stops near 10% of the pool, or at 1). Overview, or gpuggs report, weighs "
            "dollars and can try larger numbers, so it can name a different one.")


def cost(rows: list[dict], prices: dict | None = None, tried: bool = False) -> dict:
    """rows are the ranked fixes, and the ones that rest on a guess, which only get a price. tried says that sharing was
    replayed at every slowdown, so it can be told whether the answer holds up.

    prices may hold ownership, wage, hours by fix and enough. What is left out keeps its default.
    """
    rows, guesses = [r for r in rows if not r.get("guess")], [r for r in rows if r.get("guess")]
    prices = prices or {}
    own, enough = prices.get("ownership") or OWNERSHIP, prices.get("enough")
    try:
        wage, hours = staff_prices(prices)
    except ValueError as problem:
        raise ImportProblem(str(problem)) from None
    enough = ENOUGH if enough is None else enough
    if isinstance(enough, bool) or not isinstance(enough, (int, float)) or not isfinite(enough) or not .5 <= enough <= 1:
        raise ImportProblem("The share of the best gain must be from 50% to 100%.")
    rate, years = own["discount_rate"], own["years"]
    gpu = ownership_cost(own["price"], own["price"] * own["resale_share"], own["yearly_cost"], rate, years)
    out = []
    for r in rows + guesses:
        if r["id"] not in HOURS and not r["gpus"]:
            continue                # a ceiling nobody can buy
        if r["gpus"]:
            n = r["add"]
            month, covers = n * gpu, f"{n} GPUs at ${gpu:,.0f} a month each" if n > 1 else f"1 GPU at ${gpu:,.0f} a month"
        else:
            once, each = hours[r["id"]]
            month = staff_cost(once, each, wage, rate, years)
            covers = f"{_count(once, 'hour')} to set up and {_count(each, 'hour')} a month. No new hardware"
        out.append({"id": r["id"], "name": r["name"], "cut": r["cut"], "drop": r["words"], "month": month, "covers": covers})
    price = {r["id"]: r["month"] for r in out}
    harm = {r["id"] for r in rows if r.get("harm")}         # shorter on average, but big jobs pay for it
    weak = {r["id"] for r in rows if r.get("weak")}         # most of the saving is for jobs that the replay gets wrong
    left = {r["id"]: gain(r) for r in rows}
    helps = [r for r in out if left.get(r["id"], 0) >= HELPS and r["id"] not in weak]
    # Time limits are a ceiling nobody reaches, so they never lead.
    real = [r | {"month": price[r["id"]]} for r in rows if gain(r) >= HELPS and not r.get("ceiling") and r["id"] not in weak]
    # Nor does a fix that makes big jobs wait much longer. It is named, with who pays.
    fair = [r for r in real if r["id"] not in harm]
    top = leading({r["id"]: (gain(r), r["month"]) for r in fair}, [r["id"] for r in fair if not r["gpus"]], enough)
    best = next((r for r in fair if r["id"] == top), None)
    lead = best if best and not best["gpus"] else None
    line, step = "No change here cuts waiting by 5% or more.", "Fix nothing yet. Look at job order, priorities and user limits first."
    if helps:
        cheap, big = min(helps, key=lambda r: (r["id"] in harm, r["month"])), max(helps, key=lambda r: left[r["id"]])
        if lead:            # cheap and nearly as good beats cheaper and weak
            cheap = next(r for r in helps if r["id"] == top)
        line = (f"Cheapest fix that helps: {cheap['name']}, about ${cheap['month']:,.0f} a month for "
                f"{cheap['drop']} waiting. Biggest drop: "
                + ("the same one." if big is cheap else f"{big['name']}, {big['drop']}, about ${big['month']:,.0f} a month"
                   + (", the most GPUs tried." if big["id"] not in HOURS else ".")))
        step = (f"Compare buying with renting on Overview before you decide. {cheap['name']} costs the least, but does less."
                if best and best["gpus"] and cheap["id"] in HOURS and cheap["id"] not in harm else
                f"Try this one first: {cheap['name'][0].lower()}{cheap['name'][1:]}. After a month, load a new log and see "
                "if waiting really fell." if cheap["id"] in HOURS and cheap["id"] not in harm else
                "Ask the people who run big jobs before you change the order." if cheap["id"] in harm else
                "Compare buying with renting and faster code before you decide.")
    note = (f"Staff time is ${wage:,.0f} an hour. The hours are a guess. Setup is spread over {_count(years, 'year')}, "
            "like a GPU's price.")
    if wage:            # the guess matters only near this
        note += f" One GPU costs as much as {gpu / wage:.0f} staff hours a month, so compare that with your own guess."
    big = max(real, key=gain, default=None)
    answer, named, no_gpus = _answer(rows, lead, big, bool(guesses))
    # When the answer is more GPUs, another fix has to come near the most that were tried before it is named.
    against = big if named and named["gpus"] and big and big["gpus"] else named
    return {
        "answer": answer, "enough": enough, "named": named and {"id": named["id"], "name": named["name"]},
        "holds": _holds(rows, guesses, against, no_gpus, price, enough) if tried and named else None,
        "scope": _scope([r["add"] for r in rows if r.get("add")]),
        # What the list of pools and the overview say first, so they agree with this page.
        "lead": lead and {"id": lead["id"], "name": lead["name"], "words": lead["words"], "month": lead["month"],
                          "do": f"{lead['name']}. It needs no new hardware, and about ${lead['month']:,.0f} a month of staff time.",
                          "gain": f"In a replay of your own jobs, waiting falls by {lead['cut']:.0%}."},
        "rows": out, "line": line, "next": step, "wage": wage, "hours": {k: list(x) for k, x in hours.items()}, "ownership": own,
        "note": note if any(r["id"] in HOURS for r in out) else "",
    }
