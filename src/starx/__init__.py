"""StarX simulation engine. No I/O, no third-party dependencies."""
from .engine import POLICIES, Policy, Result, simulate
from .job import Job
from .metrics import Summary, error_factor, offered_load, summarize
from .synthetic import Workload, generate

__all__ = ["Job", "Policy", "POLICIES", "Result", "simulate", "Summary", "summarize",
           "offered_load", "error_factor", "Workload", "generate"]
__version__ = "0.1.0"
