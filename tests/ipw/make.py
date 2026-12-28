"""Writes the test files here by calling IPW's own export_summary_json. The tasks are made up, the format is theirs.

    git clone https://github.com/HazyResearch/intelligence-per-watt
    git -C intelligence-per-watt checkout 4f2a441b2f26a4afa1ddaf86d999ded8337e55f0
    python tests/ipw/make.py intelligence-per-watt/intelligence-per-watt/src

Their package imports every client on load, so only the two files needed are loaded.
"""
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).parent


def load(src: Path):
    for name in ("ipw", "ipw.execution"):
        sys.modules[name] = ModuleType(name)
        sys.modules[name].__path__ = []
    for name in ("trace", "exporters"):
        spec = importlib.util.spec_from_file_location(f"ipw.execution.{name}", src / "ipw/execution" / f"{name}.py")
        sys.modules[spec.name] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return sys.modules["ipw.execution.trace"], sys.modules["ipw.execution.exporters"]


def main(src: Path) -> None:
    trace, exporters = load(src)

    def tasks(n, right, seconds, joules, dollars, cpu=0.1, judge=0.0, timeouts=0):
        out = []
        for i in range(n):
            late = i >= n - timeouts
            turn = trace.TurnTrace(0, input_tokens=900, output_tokens=400, wall_clock_s=seconds, gpu_energy_joules=joules,
                                   cpu_energy_joules=None if joules is None or cpu is None else joules * cpu, cost_usd=dollars)
            out.append(trace.QueryTrace(
                query_id=f"q{i}", workload_type="agentic", turns=[turn], total_wall_clock_s=seconds, completed=not late,
                timed_out=late, is_resolved=None if late else i < right,
                judge_gpu_energy_joules=judge or None, judge_cpu_energy_joules=judge or None))
        return out

    def run(model, **more):       # the settings `ipw run` records
        return {"agent": "react", "model": model, "dataset": "gaia", "max_queries": None, "concurrency": 1, **more}

    write = lambda name, *args, **more: exporters.export_summary_json(*args, HERE / f"{name}.json", **more)
    write("run", tasks(120, 78, 240.0, 30000.0, .05, judge=5000.0), run("small-model"))
    write("run-other", tasks(120, 90, 600.0, 90000.0, .20), run("big-model"))
    write("run-timeouts", tasks(40, 24, 300.0, 40000.0, .07, timeouts=8), run("slow-model", dataset="hle"))
    write("run-overlapping", tasks(120, 80, 240.0, 30000.0, .05), run("busy-model", concurrency=8))
    write("run-cloud", tasks(120, 100, 60.0, None, .40), run("cloud-model"))
    write("run-gpu-only", tasks(120, 70, 200.0, 20000.0, None, cpu=None), run("gpu-only-model"))
    write("run-partial", tasks(60, 40, 240.0, 30000.0, .05) + tasks(60, 38, 240.0, None, None), run("patchy-model"))
    # `ipw bench` measures the whole run, and records no concurrency.
    write("bench", tasks(120, 85, 240.0, None, .06), {"agent": "react", "model": "bench-model", "dataset": "gaia", "client": "vllm"},
          bench_energy={"gpu_energy_joules": 4.2e6, "cpu_energy_joules": 6e5, "avg_gpu_power_watts": 900.0})


if __name__ == "__main__":
    main(Path(sys.argv[1]))
