import json
import zlib
from base64 import b64encode

import pytest

from gpuggs.jobstats import MOST, memory, usage


def pack(data):
    c = zlib.compressobj(wbits=31)
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return "JS1:" + b64encode(c.compress(raw) + c.flush()).decode()


def node(**fields):
    return {"nodes": fields, "total_time": 100, "gpus": 2}


def test_averages_over_every_gpu_and_node():
    text = pack(node(a={"gpu_utilization": {"0": 10, "1": 30.0}, "gpu_used_memory": {"0": 1, "1": 1},
                        "gpu_total_memory": {"0": 10, "1": 10}},
                     b={"gpu_utilization": {"0": 80}, "gpu_used_memory": {"0": 7}, "gpu_total_memory": {"0": 10}, "total_time": 5}))
    assert usage(text) == (40, 30)


def test_memory_may_be_missing():
    assert usage(pack(node(a={"gpu_utilization": {"0": 0}}))) == (0, None)


@pytest.mark.parametrize("text", [
    "", "JS1:", "JS1:Short", "JS1:None", "a note", "JS1:!!!!", pack({}), pack([]), pack(node(a={})), pack(node(a=None)), pack(b"{"),
    pack(node(a={"gpu_utilization": {"0": 120}})), pack(node(a={"gpu_utilization": {"0": "x"}})), pack(node(a={"gpu_utilization": 3})),
    pack(node(a={"gpu_utilization": {"0": 5}}))[:-12], pack(b" " * (MOST + 1)),
])
def test_anything_else_is_unknown_never_zero(text):
    assert usage(text) is None


def test_peak_memory_is_the_fullest_gpu_in_gb():
    gb = 2 ** 30
    text = pack(node(a={"gpu_utilization": {"0": 10, "1": 30}, "gpu_used_memory": {"0": 30 * gb, "1": 41 * gb},
                        "gpu_total_memory": {"0": 80 * gb, "1": 80 * gb}}))
    assert memory(text) == (41, 80)
    assert memory(pack(node(a={"gpu_utilization": {"0": 0}}))) is None and memory("JS1:Short") is None
