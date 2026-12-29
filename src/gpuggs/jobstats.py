"""Read the usage summary that Jobstats can store in Slurm's AdminComment field.

The field holds "JS1:" and then base64 of gzipped JSON. For each node it may list, for each GPU, the average
utilization in percent and the bytes of memory used and present. This reader was written from that layout alone.
"""
from __future__ import annotations

import json
import zlib
from base64 import b64decode
from math import isfinite

PREFIX = "JS1:"
MOST = 4_000_000        # bytes after unpacking. A longer summary is refused, so a bad file cannot fill the memory


def usage(comment: str) -> tuple[float, float | None] | None:
    """Average percent of compute and of memory used over a job's GPUs. None when there is no usable summary."""
    if not comment.startswith(PREFIX):
        return None
    try:
        unpack = zlib.decompressobj(31)     # 31 reads the gzip format
        text = unpack.decompress(b64decode(comment[len(PREFIX):], validate=True), MOST)
        if not unpack.eof:
            return None
        nodes = json.loads(text)["nodes"].values()
        read = lambda name: [float(x) for node in nodes for x in (node.get(name) or {}).values()]
        compute, used, total = read("gpu_utilization"), read("gpu_used_memory"), read("gpu_total_memory")
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, zlib.error):
        return None     # "Short" and "None" are what Jobstats writes when it has nothing
    if not compute or not all(isfinite(x) and 0 <= x <= 100 for x in compute):
        return None
    good = len(used) == len(total) == len(compute) and sum(total) > 0 and all(isfinite(x) and x >= 0 for x in used + total)
    return sum(compute) / len(compute), min(100.0, 100 * sum(used) / sum(total)) if good else None
