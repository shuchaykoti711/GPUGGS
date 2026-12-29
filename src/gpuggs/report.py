"""One report, as self-contained HTML or as Markdown. Both are drawn from the same blocks."""
from __future__ import annotations

import re
from html import escape

from . import __version__
from .economics import MARGIN, busy, percent
from .scenario import DEFAULT, SOURCES, Scenario, default_price
from .study import demand_words

PURPOSE = "When buying, renting, rescheduling or optimizing GPUs becomes worthwhile, by future demand."
STYLE = """:root{color-scheme:dark}
body{font:15px/1.5 system-ui,sans-serif;color:#efefef;background:#0f0f0f;max-width:900px;margin:32px auto;padding:0 16px}
h1{font-size:24px}h2{font-size:18px;margin-top:32px}h3{font-size:15px;margin-top:24px}.answer{font-size:19px}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:6px 12px;border-bottom:1px solid #383838;white-space:nowrap;font-weight:400}
th:first-child,td:first-child{text-align:left;padding-left:0}
.bars{display:grid;grid-template-columns:max-content 1fr max-content;gap:10px 12px;align-items:center;margin:16px 0}
.bars i{height:12px;border-radius:0 4px 4px 0;background:#3987e5;min-width:2px}.bars i.less{background:#d95926}.bars b{font-weight:600}
.facts th,.facts td{text-align:left;white-space:normal}thead th{color:#a6a6a6}
@media print{body{color:#191919;background:#fff}th,td{border-color:#ddd}thead th{color:#5f5f5f}}"""


def money(x: float) -> str:
    return f"{'-' if round(x) < 0 else ''}${abs(round(x)):,}"


def _inputs(s: Scenario, view: dict) -> list[list[str]]:
    raw, own, cloud, q = s.raw, s.raw["ownership"], s.raw["cloud"], view["quality"]
    kind = "example" if raw.get("prices_are_example") else "set by the user"
    if q:
        jobs = f"Imported log, {q['rows_kept']:,} jobs, {q['first']} to {q['last']}"
        jobs += f", partition {q['partition']}" if q["partition"] else ""
    else:
        w = raw["workload"]
        jobs = (f"Synthetic, {w['load']:.0%} load, median runtime {w['median_runtime_h']:g} h, sigma {w['sigma']:g}, "
                f"at most {w['max_runtime_h']:g} h")
    optimize = [[f"{o.label}: {o.hours:g} engineering hours at ${o.wage:g} an hour"
                 + (f", plus ${o.other:,.0f} once" if o.other else "")
                 + (f". Speedup from {len(o.measured)} jobs you measured" if o.measured else ""),
                 "Measured" if o.measured else "Assumed"]
                for o in s.options if o.kind == "optimize"]
    rented = [["Committed rental", f"{o.add_gpus} GPUs at ${o.price:,.2f} per GPU-hour for {o.months} months, paid for every hour",
               "Entered"] for o in s.options if o.kind == "commit"]
    origin = lambda *names: "Assumed" if all(raw[n] == DEFAULT[n] for n in names) else "Entered"
    wide = lambda key, unit: f"${s.price_range[key][0]:,g} to ${s.price_range[key][1]:,g}{unit}"
    return [["Workload", jobs, "Measured" if q else origin("workload")],
            ["Pool", f"{s.gpus} GPUs, policy {s.policy}, never recommended at {percent(s.margin)} busy or more", origin("pool")],
            ["Value of an hour", f"${s.v:,g} per job-hour of earlier results", origin("v")],
            ["Prices", f"{kind}, as of {raw['prices_as_of']}", ""],
            *(row for name, x in SOURCES.items() if default_price(raw, name) for row in (
                ["Price source", x["text"], "Assumed" if name == "gpu" else "Published"],
                *(["Listing", f"{i['seller']}: {i['item']}, {i['price']}. {i['status']}, seen {i['seen']}. {i['url']}",
                   "Published"]
                  for i in x["listings"]))),
            ["Owned GPU", f"${own['price']:,g} with {own['resale_share']:.0%} resale, ${own['yearly_cost']:,g} a year to run, "
                          f"{own['discount_rate']:.1%} discount rate, {own['years']} years: ${s.gpu_month:,.2f} a month",
             origin("ownership")],
            ["Cloud", f"${cloud['price_per_gpu_hour']:,.2f} per GPU-hour, ${cloud['fee_per_job']:,.2f} per job, "
                      f"{cloud['provision_min']:g} minutes to start, "
                      + ("no limit on GPUs" if s.cloud.max_gpus is None else f"at most {s.cloud.max_gpus:,} GPUs at once")
                      + f", {s.cloud.speed:g}x your speed",
             "Entered" if raw["cloud"] != DEFAULT["cloud"] else "Published price, rest assumed"],
            *rented,
            *([f"{name} price range", wide(key, unit), "Entered"]
              for key, name, unit in (("gpu", "GPU", ""), ("cloud", "Cloud", " an hour")) if key in s.price_range),
            *(["Optimization", *x] for x in optimize),
            ["Induced demand", f"on, elasticity {s.elasticity:g} (experimental)" if s.elasticity else "off", "Assumed"]]


def too_busy(row: dict, margin: float) -> str:
    """Why an option is not recommended."""
    if row["level"] == "over":
        return "Demand exceeds capacity, the queue keeps growing"
    if row["load"] < MARGIN:
        return f"Past the {percent(margin)} cutoff"
    return "Little headroom" if row["kind"] == "rent" else "Very long waits, little headroom"


def _table(d: dict, k: int, dollars: bool, margin: float, guesses: dict) -> tuple:
    over = d["overloaded"]
    head = ["Option", *([] if not dollars else ["Total cost / month"] if over else ["Net benefit / month"]),
            *(["Cash / month"] if dollars else []), "Mean wait", "Mean turnaround", "Cloud GPU-hours / month",
            *(["Pays off", "10th percentile", "Mean of worst tenth"] if dollars and not over else []), "Load"]
    rows = []
    for r in sorted(d["options"], key=lambda r: r["guess"]):        # guessed speedups last
        name = r["id"] + (f" ({guesses[r['id']]})" if r["guess"] else "")
        name += (" (highest gain)" if dollars and not over and r["id"] == d["cells"][k]["best"] else
                 " (lowest cost)" if dollars and r["id"] == d["cells"][k]["best"] else "")
        if not (r["carries"] and r["by_v"]):
            rows.append([name, too_busy(r, margin), *[""] * (len(head) - 3), busy(r["load"], margin)])
            continue
        p = r["by_v"][k]
        first = [money(p["total_cost"] if over else p["net"]), money(r["cash"])] if dollars else []
        last = [f"{p['share_positive']:.0%}", money(p["p10"]), money(p["worst_tenth"])] if dollars and not over else []
        if r["kind"] == "keep":
            last = ["-"] * len(last)
        rows.append([name, *first, f"{r['wait_h']:.2f} h", f"{r['turnaround_h']:.2f} h", f"{r['cloud_gpu_hours']:,.0f}", *last,
                     f"{r['load']:.0%}"])
    return "table", head, rows


def _turn(ends: dict, places: int) -> str:
    """Break-even points of one price in words."""
    parts = [f"{side} ${ends[side]['at']:,.{places}f}: {ends[side]['id']}" for side in ("below", "above") if ends[side]]
    return "; ".join(parts) or "no change"


def match_table(rows: list[dict]) -> tuple:
    """Recorded waits beside replayed ones."""
    span = lambda h: f"{h * 60:.0f} min" if h < 1 else f"{h:,.1f} h"
    return ("table", ["Jobs", "Count", "Real average wait", "Replayed", "Off by"],
            [[r["who"], f"{r['jobs']:,}", span(r["real_h"]), span(r["replayed_h"]), f"{r['factor']:.2f}x"] for r in rows])


def scope(s: Scenario) -> str:
    """Why the dollar answer and Which fix can name different numbers of GPUs. For a log that Which fix can replay."""
    sizes = sorted({o.add_gpus for o in s.options if o.kind == "buy"})
    tried = f" and tried buying {', '.join(map(str, sizes[:-1]))}{' and ' if sizes[:-1] else ''}{sizes[-1]} more" if sizes else ""
    return (f"This weighs dollars{tried}. Which fix, or gpuggs diagnose, compares time instead and tries only up to about 10% more "
            "GPUs, so it can name a different number. It also tests stopping idle jobs, sharing GPUs and job order.")


def blocks(s: Scenario, view: dict, first: dict | None = None) -> list[tuple]:
    """first is the fix that comes before the dollar answer, with do and gain, from a diagnosis of the log."""
    k = min(range(len(s.v_grid)), key=lambda i: abs(s.v_grid[i] - s.v))
    grade, q, dollars = view["reliability"], view["quality"], view["advice"] != "none"
    act = view["action"][k] if view["advice"] == "full" else None
    answer = {"full": act["do"] if act else view["answer"][k],
              "results": "The engine reproduces this pool only roughly, so there is no headline recommendation.",
              "none": "This log does not support dollar advice."}[view["advice"]]
    note = view["speedup"][k] if view["advice"] == "full" else None
    assumed = [("p", act["if"]), *([("p", act["second"])] if "second" in act else []), ("p", view["answer"][k]),
               *([("p", view["faster"][k])] if view["faster"][k] else [])] if act else []
    if act and view["scope"]:
        assumed.append(("p", view["scope"]))
    if note:
        assumed.append(("p", f"G-PUGGs did not measure this speedup itself. {note['without']}"))
    # The same main answer as the app: a fix with no new hardware first, unless both say the same.
    top = ([("answer", first["do"]), ("p", first["gain"]), ("p", f"Of buying, renting and scheduling: {answer}" if act else answer)]
           if first else [("answer", answer)])
    out = [("h1", f"G-PUGGs report: {s.name}"), ("p", PURPOSE), *top, *assumed,
           *([("h2", "How well this matches your cluster"), match_table(grade["by_size"]),
              ("p", "Slurm priorities, fairshare and limits are not modeled.")] if grade.get("by_size") else []),
           ("h2", "Reliability"), ("p", f"{grade['label']}. {grade['reason']}"), ("p", grade["note"])]
    if q:
        dropped = ", ".join(f"{name}: {n:,}" for name, n in q["dropped"].items()) or "none"
        out.append(("ul", [f"{q['rows_kept']:,} of {q['rows_read']:,} rows used. Dropped rows: {dropped}. "
                           f"{q['gpu_hours_dropped_share']:.1%} of GPU-hours dropped.", *q["warnings"]]))
    out += [("h2", "Inputs"), ("table", ["Input", "Value", "Origin"], _inputs(s, view)), ("h2", "Results")]
    out.append(("p", f"All waits and costs below are simulated, {view['replicates']} separate years for each option." + (
        ' "Pays off" is the share of those years with a net benefit above zero, not a probability of the future.' if dollars else "")))
    for d in view["scenarios"]:
        words = demand_words(d["name"], d["multiplier"])
        out.append(("h3", words[0].upper() + words[1:]))
        if d["overloaded"]:
            load = d["options"][0]["load"]
            why = (f"The current pool is asked for {busy(load, s.margin)} of its GPU-hours. "
                   "Demand exceeds capacity, so the queue keeps growing."
                   if d["level"] == "over" else
                   f"The current pool would be {busy(load, s.margin)} busy. It has very long waits and little headroom.")
            out.append(("p", why
                        + (" Options are ranked by total cost: cash plus the value of all turnaround hours." if dollars else "")))
        out.append(_table(d, k, dollars, s.margin, {o["id"]: o["guess"] for o in view["options"] if "guess" in o}))
    if dollars:
        safe = view["safest"][k]
        if deals := [f"{o['id']}: {o['commit']['words']}" for o in view["options"] if "commit" in o]:
            out += [("h3", "Rent by the hour or commit"), ("ul", deals)]
        below = f"below {percent(s.margin)} busy"
        words = f"No listed option stays {below} in every scenario."
        if safe["id"]:
            words = (f"{safe['id']}. It stays {below} in every scenario and is never more than "
                     f"{money(safe['max_regret'])} a month behind the best option.")
        out += [("h2", "Safest option"), ("p", words), ("h2", "What would change the answer"),
                ("p", f"These go by gain alone. A fix with no new hardware leads when it gets {percent(s.enough)} of the best gain."),
                ("ul", view["changes"][k]),
                ("h3", "If prices change"),
                ("table", ["Price", *(d["name"] if d["multiplier"] != 1 else "Today" for d in view["scenarios"])],
                 [[f"{x['what']} {x['price']}" + (f" ({x['case'].lower()})" if x["case"] else ""),
                   *(b or f"None {below}" for b in x["best"])]
                  for x in view["prices"][k]]),
                ("h3", "Break-even prices"), ("p", "Where the best option changes if one price moves and everything else stays."),
                ("table", ["Demand", "Best now", "GPU price", "Cloud price an hour"],
                 [["Today" if x["demand"] == "same" else x["demand"], x["best"] or f"None {below}",
                   _turn(x["gpu"], 0), _turn(x["cloud"], 2)]
                  for x in view["break_even"][k]]),
                *([("ul", view["turns"][k])] if view["turns"][k] else [])]
    out += [("h2", "Limits"), ("ul", view["limits"]), ("h2", "Reproduce"),
            ("table", ["Item", "Value"], [["G-PUGGs version", __version__], ["Seed", str(s.seed)], ["Input hash", s.input_hash],
                                          *([["Log hash", q["hash"]]] if q else [])])]
    return out


def _html(items: list[tuple], title: str) -> str:
    out = []
    for kind, *body in items:
        if kind == "ul":
            out.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in body[0]) + "</ul>")
        elif kind == "table":
            row = lambda cells, tag: "<tr>" + "".join(f"<{tag}>{escape(c)}</{tag}>" for c in cells) + "</tr>"
            facts = ' class="facts"' if body[0][:2] in (["Input", "Value"], ["Item", "Value"]) else ""
            out.append(f'<div class="scroll"><table{facts}><thead>{row(body[0], "th")}</thead><tbody>'
                       + "".join(row(r, "td") for r in body[1]) + "</tbody></table></div>")
        elif kind == "bars":
            top = max((abs(x) for _, x, _ in body[0]), default=0) or 1
            out.append('<div class="bars">' + "".join(
                f'<span>{escape(name)}</span><i class="{"less" if x < 0 else ""}" style="width:{abs(x) / top:.1%}"></i>'
                f"<b>{escape(words)}</b>"
                for name, x, words in body[0]) + "</div>")
        else:
            out.append(f'<p class="answer">{escape(body[0])}</p>' if kind == "answer" else f"<{kind}>{escape(body[0])}</{kind}>")
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(title)}</title><style>{STYLE}</style></head><body>\n" + "\n".join(out) + "\n</body></html>\n")


def _plain(text: str) -> str:
    """Markdown with nothing active in it."""
    return re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", re.sub(r"\s+", " ", text)).replace("\\<", "&lt;").replace("\\>", "&gt;")


def _markdown(items: list[tuple]) -> str:
    out = []
    for kind, *body in items:
        if kind == "ul":
            out.append("\n".join(f"- {_plain(x)}" for x in body[0]))
        elif kind == "table":
            row = lambda cells: "| " + " | ".join(_plain(c) for c in cells) + " |"
            out.append("\n".join([row(body[0]), "|" + " --- |" * len(body[0]), *map(row, body[1])]))
        elif kind == "bars":
            continue                    # the table under it has the same numbers
        elif kind == "answer":
            out.append(f"**{_plain(body[0])}**")
        else:
            out.append({"h1": "# ", "h2": "## ", "h3": "### ", "p": ""}[kind] + _plain(body[0]))
    return "\n\n".join(out) + "\n"


def draw(items: list[tuple], title: str, form: str) -> str:
    """form is html or md."""
    return _html(items, title) if form == "html" else _markdown(items)


def render(s: Scenario, view: dict, form: str, first: dict | None = None) -> str:
    return draw(blocks(s, view, first), f"G-PUGGs report: {s.name}", form)
