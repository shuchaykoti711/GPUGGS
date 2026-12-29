"""Read the usage summary that Jobstats can store in Slurm's AdminComment field.

The field holds "JS1:" and then base64 of gzipped JSON. For each node it may list, for each GPU, the average
utilization in percent, and the most memory in use at any moment and the memory present, in bytes. This reader was
written from that layout alone.
"""
from __future__ import annotations

import json
import zlib
from base64 import b64decode
from math import isfinite

PREFIX = "JS1:"
GB = 2 ** 30             # an "80 GB" card reports about 80 of these
MOST = 4_000_000        # bytes after unpacking. A longer summary is refused, so a bad file cannot fill the memory


def usage(comment: str) -> tuple[float, float | None] | None:
    """Percent of compute, on average, and of memory, at its peak, over a job's GPUs. None without a usable summary."""
    return summary(comment)[0]


def memory(comment: str) -> tuple[float, float] | None:
    """The peak memory of a job's fullest GPU, and the size of that GPU's memory, in GB. None when it is not there."""
    return summary(comment)[1]


def summary(comment: str) -> tuple[tuple[float, float | None] | None, tuple[float, float] | None]:
    """Both of the above, from one reading."""
    if not comment.startswith(PREFIX):
        return None, None
    try:
        unpack = zlib.decompressobj(31)     # 31 reads the gzip format
        text = unpack.decompress(b64decode(comment[len(PREFIX):], validate=True), MOST)
        if not unpack.eof:
            return None, None
        nodes = json.loads(text)["nodes"].values()
        read = lambda name: [float(x) for node in nodes for x in (node.get(name) or {}).values()]
        compute, used, total = read("gpu_utilization"), read("gpu_used_memory"), read("gpu_total_memory")
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, zlib.error):
        return None, None     # "Short" and "None" are what Jobstats writes when it has nothing
    if not compute or not all(isfinite(x) and 0 <= x <= 100 for x in compute):
        return None, None
    good = len(used) == len(total) == len(compute) and all(isfinite(x) and x >= 0 for x in used + total) and min(total) > 0
    peak = max(zip(used, total)) if good else None
    return ((sum(compute) / len(compute), min(100.0, 100 * sum(used) / sum(total)) if good else None),
            (peak[0] / GB, peak[1] / GB) if peak else None)
