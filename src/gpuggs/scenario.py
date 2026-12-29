"""The scenario: one JSON object that the CLI reads and the web app edits.

Parsing checks every field and names the one that is wrong.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite

from .economics import ENOUGH, KINDS, MARGIN, WAGE, Cloud, Option, measured_speedup, ownership_cost, staff_prices
from .engine import POLICIES
from .synthetic import Workload

SCHEMA_VERSION = 1

DEFAULT = {
    "schema_version": SCHEMA_VERSION,
    "name": "Example lab",
    "seed": 1,
    "replicates": 60,
    "workload": {"kind": "synthetic", "load": .7, "median_runtime_h": 1.187, "sigma": 1.8, "max_runtime_h": 168,
                 "gpu_mix": [[1, .7], [2, .2], [4, .1]], "users": 6, "padding": [1, 3]},
    "pool": {"gpus": 8, "policy": "easy"},
    "ownership": {"price": 33000, "resale_share": .2, "yearly_cost": 2600, "discount_rate": .1, "years": 3},
    "cloud": {"price_per_gpu_hour": 2.89, "fee_per_job": 0, "provision_min": 10},
    "prices_as_of": "2026-12-28",
    "prices_are_example": True,
    "options": [{"kind": "keep"}, {"kind": "buy", "add_gpus": 1}, {"kind": "buy", "add_gpus": 2}, {"kind": "buy", "add_gpus": 4},
                {"kind": "rent", "max_wait_h": 4}, {"kind": "rent", "max_wait_h": 24},
                {"kind": "optimize", "speedup": 1.2, "share": 1, "hours": 80, "wage": WAGE}],
    "demand": [{"name": "-20%", "multiplier": .8}, {"name": "same", "multiplier": 1}, {"name": "+25%", "multiplier": 1.25},
               {"name": "+50%", "multiplier": 1.5}, {"name": "+100%", "multiplier": 2}],
    "v": 1,
    "v_grid": [.25, .5, 1, 2, 5, 10],
    "induced": {"on": False, "elasticity": .5},
}
# Advanced fields a scenario may leave out. Without them results are the same as before the fields existed.
#   pool.cutoff            GPUs this busy or more are never recommended (default .95)
#   cloud.max_gpus         most cloud GPUs at once (default null, unlimited)
#   cloud.speed            cloud GPU speed relative to yours (default 1)
#   price_range            {"gpu": [low, high], "cloud": [low, high]}, either may be null
#   enough                 a fix with no new hardware leads when it gets this share of the best gain (default .9)
#   staff                  {"wage": dollars an hour, "hours": {"backfill": [to set up, a month], ...}}, for fixes that take staff time
#   options[] of kind commit   {"gpus", "price_per_gpu_hour", "months"}: cloud GPUs rented for good, paid for every hour
#   options[].other_cost   one-time cost of an optimize option besides its hours (default 0)
#   options[].measured     [[hours before, hours after], ...]. Its speedup replaces options[].speedup


# Where the two default prices come from. Both are for one card, the NVIDIA H100 PCIe 80GB. listings is what sellers showed.
SOURCES = {
    "gpu": {
        "text": "Rough estimate, not a quote. NVIDIA publishes no price for the H100 PCIe 80GB, and sellers disagree. $33,000 is "
                "about midway between the first two listings below. It is for the card only. The server is extra.",
        "listings": [
            {"seller": "Supermicro store", "item": "H100 PCIe 80GB, GPU-NVH100-80", "price": "$27,295.40", "status": "Out of stock",
             "seen": "2026-12-28", "url": "https://store.supermicro.com/us_en/supermicro-nvidia-h100-pcie-gen-5-0-x16-graphics-card-"
                                          "gpu-nvh100-80.html"},
            {"seller": "Optdex", "item": "H100 PCIe 80GB, 900-21010-0000-000", "price": "$38,995",
             "status": "Low stock, says the seller", "seen": "2026-12-28",
             "url": "https://www.optdex.com/products/nvidia-h100-tensor-core-gpu"},
            {"seller": "SPW Industrial", "item": "H100 PCIe 80GB, 900-21010-0000-000", "price": "$73,335.87",
             "status": "In stock, says the seller", "seen": "2026-12-28",
             "url": "https://spwindustrial.com/nvidia-900-21010-0000-000-graphics-processing-unit-gpu-h100-80gb-hbm2e-memory/"}]},
    "cloud": {
        "text": "NVIDIA H100 PCIe 80GB: $2.89 an hour, Runpod on-demand price seen on 2026-12-28.",
        "listings": [
            {"seller": "Runpod", "item": "H100 PCIe 80GB, on demand", "price": "$2.89 an hour",
             "status": "Offered, live stock not checked", "seen": "2026-12-28", "url": "https://www.runpod.io/pricing"},
            {"seller": "Hyperstack", "item": "H100 80GB, on demand", "price": "$2.70 an hour",
             "status": "Offered, live stock not checked", "seen": "2026-12-28", "url": "https://www.hyperstack.cloud/gpu-pricing"}]},
}


def default_price(raw: dict, kind: str) -> bool:
    """Whether a price is still the default, so its source applies."""
    part, key = {"gpu": ("ownership", "price"), "cloud": ("cloud", "price_per_gpu_hour")}[kind]
    return raw[part][key] == DEFAULT[part][key]


class ScenarioError(ValueError):
    """A scenario field is missing or out of range. The message names it."""


@dataclass(frozen=True, slots=True)
class Demand:
    name: str
    multiplier: float


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    seed: int
    replicates: int
    workload: Workload | None      # None means an imported log
    partition: str | None          # which partition of the imported log
    gpu_type: str | None           # which GPU type of it, or "all" to combine them on purpose
    no_slices: bool                # leave out jobs that used a slice of a GPU
    gpus: int
    policy: str
    gpu_month: float
    rate: float
    years: int
    cloud: Cloud
    options: tuple[Option, ...]
    demand: tuple[Demand, ...]
    v: float
    v_grid: tuple[float, ...]      # always contains v
    elasticity: float              # 0 when induced demand is off
    margin: float                  # the safety cutoff
    enough: float                  # the share of the best gain at which a fix with no new hardware leads
    price_range: dict              # "gpu" and "cloud" to (low, high), where given
    raw: dict

    @property
    def imported(self) -> bool:
        return self.workload is None

    @property
    def physics(self) -> tuple:
        """Everything simulations depend on, apart from the option and demand. Prices are not here."""
        return (self.workload, self.gpus, self.policy, self.cloud.provision, self.cloud.max_gpus, self.cloud.speed, self.seed)

    @property
    def input_hash(self) -> str:
        return sha256(json.dumps(self.raw, sort_keys=True, allow_nan=False).encode()).hexdigest()[:12]


class _Fields:
    def __init__(self, data, path):
        if not isinstance(data, dict):
            raise ScenarioError(f"{path or 'scenario'} must be an object")
        self.data, self.path = data, path

    def _get(self, key):
        where = f"{self.path}.{key}" if self.path else key
        if key not in self.data:
            raise ScenarioError(f"{where} is missing")
        return self.data[key], where

    def number(self, key, low, high, *, whole=False):
        x, where = self._get(key)
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x):
            raise ScenarioError(f"{where} must be a number")
        if whole and int(x) != x:
            raise ScenarioError(f"{where} must be a whole number")
        if not low <= x <= high:
            raise ScenarioError(f"{where} must be between {low:g} and {high:g}, got {x:g}")
        return int(x) if whole else x

    def maybe(self, key, default, low, high, *, whole=False):
        """An optional number. Missing and null both mean the default."""
        return default if self.data.get(key) is None else self.number(key, low, high, whole=whole)

    def text(self, key, choices=None):
        x, where = self._get(key)
        if not isinstance(x, str) or not x.strip() or len(x) > 200:
            raise ScenarioError(f"{where} must be a short text")
        if choices and x not in choices:
            raise ScenarioError(f"{where} must be one of {', '.join(choices)}, got {x!r}")
        return x

    def items(self, key, most):
        x, where = self._get(key)
        if not isinstance(x, list) or not 1 <= len(x) <= most:
            raise ScenarioError(f"{where} must be a list of 1 to {most} entries")
        return x, where

    def part(self, key):
        x, where = self._get(key)
        return _Fields(x, where)


def _guard(where, build):
    try:
        return build()
    except ScenarioError:
        raise
    except (TypeError, ValueError, OverflowError) as error:
        raise ScenarioError(f"{where}: {error}") from None


def _workload(f: _Fields, gpus: int) -> Workload | None:
    if f.text("kind", ("synthetic", "import")) == "import":
        return None
    mix, where = f.items("gpu_mix", 8)
    if any(not isinstance(x, (list, tuple)) or len(x) != 2 for x in mix):
        raise ScenarioError(f"{where} entries must be [GPUs, weight]")
    pads, pad_where = f.items("padding", 2)
    if len(pads) != 2:
        raise ScenarioError(f"{pad_where} must be [low, high]")
    return _guard("workload", lambda: Workload(
        gpus=gpus, load=f.number("load", .01, 3), median_runtime=f.number("median_runtime_h", .01, 1000) * 3600,
        sigma=f.number("sigma", 0, 3), max_runtime=f.number("max_runtime_h", .01, 2000) * 3600,
        gpu_mix=tuple((int(g), float(p)) for g, p in mix), users=f.number("users", 1, 1000, whole=True),
        padding=(float(pads[0]), float(pads[1]))))


def _option(f: _Fields, wage: float, staff: dict) -> Option:
    kind = f.text("kind", KINDS)
    if kind == "buy":
        return Option(kind, add_gpus=f.number("add_gpus", 1, 512, whole=True))
    if kind == "commit":
        return Option(kind, add_gpus=f.number("gpus", 1, 512, whole=True), price=f.number("price_per_gpu_hour", 0, 1e4),
                      months=f.number("months", 1, 240, whole=True))
    if kind == "rent":
        return Option(kind, max_wait_h=f.number("max_wait_h", 0, 10_000))
    if kind == "optimize":
        runs = _runs(f)
        return _guard(f.path, lambda: Option(
            kind, speedup=measured_speedup(runs) if runs else f.number("speedup", 1, 1000), share=f.number("share", 0, 1),
            hours=f.number("hours", 0, 1e6), wage=f.number("wage", 0, 1e5), other=f.maybe("other_cost", 0, 0, 1e9), measured=runs))
    if kind == "reschedule":
        return Option(kind, hours=staff["backfill"][0], monthly=staff["backfill"][1], wage=wage)
    return Option(kind)


def _pair(f: _Fields, key, low, high) -> tuple[float, float]:
    x, where = f._get(key)
    if not isinstance(x, (list, tuple)) or len(x) != 2:
        raise ScenarioError(f"{where} must be two numbers")
    pair = _Fields(dict(enumerate(x)), where)
    return pair.number(0, low, high), pair.number(1, low, high)


def _runs(f: _Fields) -> tuple[tuple[float, float], ...]:
    if f.data.get("measured") is None:
        return ()
    rows, where = f.items("measured", 50)
    rows = _Fields(dict(enumerate(rows)), where)
    return tuple(_pair(rows, i, 1e-6, 1e5) for i in rows.data)


def _price_range(f: _Fields, now: dict) -> dict:
    if f.data.get("price_range") is None:
        return {}
    given, out = f.part("price_range"), {}
    for key, price in now.items():
        if given.data.get(key) is not None:
            low, high = _pair(given, key, 0, 1e7)
            if not low <= price <= high:
                raise ScenarioError(f"price_range.{key} must go from a low to a high price with your price of {price:g} in between")
            out[key] = low, high
    return out


def parse(data: dict) -> Scenario:
    f = _Fields(data, "")
    version = f.number("schema_version", 0, 1e9)
    if version != SCHEMA_VERSION:
        raise ScenarioError(f"schema_version {version:g} is not supported; this version reads {SCHEMA_VERSION}")
    pool, own, cloud, induced = f.part("pool"), f.part("ownership"), f.part("cloud"), f.part("induced")
    gpus = pool.number("gpus", 1, 512, whole=True)
    policy = pool.text("policy", tuple(POLICIES))
    rate, years = own.number("discount_rate", 0, 1), own.number("years", 1, 20, whole=True)
    price = own.number("price", 0, 1e7)
    gpu_month = ownership_cost(price, price * own.number("resale_share", 0, 1), own.number("yearly_cost", 0, 1e7), rate, years)

    staff = _guard("staff", lambda: staff_prices(data.get("staff")))
    options = [_option(_Fields(x, f"options[{i}]"), *staff) for i, x in enumerate(f.items("options", 9)[0])]
    if policy != "fcfs" and any(o.kind == "reschedule" for o in options):
        raise ScenarioError("options: switching to backfill is only an option when the pool runs fcfs")
    options = [Option("keep"), *(o for o in options if o.kind != "keep")]   # the baseline is always there, first
    if len({o.label for o in options}) != len(options):
        raise ScenarioError("options must differ from each other")

    entries = [_Fields(x, f"demand[{i}]") for i, x in enumerate(f.items("demand", 8)[0])]
    demand = sorted((Demand(e.text("name"), e.number("multiplier", .05, 4)) for e in entries), key=lambda d: d.multiplier)
    if len({d.name for d in demand}) != len(demand) or len({d.multiplier for d in demand}) != len(demand):
        raise ScenarioError("demand scenarios need different names and multipliers")

    v = f.number("v", 0, 1e6)
    grid = _Fields(dict(enumerate(f.items("v_grid", 12)[0])), "v_grid")
    v_grid = tuple(sorted({v, *(grid.number(i, 0, 1e6) for i in grid.data)}))
    on = induced.data.get("on")
    if not isinstance(on, bool):
        raise ScenarioError("induced.on must be true or false")
    elasticity = induced.number("elasticity", 0, 2)
    f.text("prices_as_of")
    work = f.part("workload")
    workload = _workload(work, gpus)
    partition = work.data.get("partition") if workload is None else None
    if partition:           # an empty name is a real one: some logs leave it out
        partition = work.text("partition")
    gpu_type = work.text("gpu_type") if workload is None and work.data.get("gpu_type") else None
    no_slices = workload is None and work.data.get("no_slices") is True
    try:
        json.dumps(data, allow_nan=False)
    except ValueError:
        raise ScenarioError("every number must be finite") from None
    return Scenario(
        name=f.text("name"), seed=f.number("seed", 0, 1e9, whole=True), replicates=f.number("replicates", 1, 200, whole=True),
        workload=workload, partition=partition, gpu_type=gpu_type, no_slices=no_slices,
        gpus=gpus, policy=policy, gpu_month=gpu_month, rate=rate, years=years,
        cloud=Cloud(cloud.number("price_per_gpu_hour", 0, 1e4), cloud.number("fee_per_job", 0, 1e5),
                    cloud.number("provision_min", 0, 1e5) * 60, cloud.maybe("max_gpus", None, 1, 1e5, whole=True),
                    cloud.maybe("speed", 1, .1, 10)),
        options=tuple(options), demand=tuple(demand), v=v, v_grid=v_grid, elasticity=elasticity if on else 0,
        margin=pool.maybe("cutoff", MARGIN, .5, .99), enough=f.maybe("enough", ENOUGH, .5, 1),
        price_range=_price_range(f, {"gpu": price, "cloud": cloud.number("price_per_gpu_hour", 0, 1e4)}), raw=data)
