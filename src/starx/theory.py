"""Exact queueing results the engine is tested against. All are mean waits, excluding service."""
from __future__ import annotations


def erlang_c(servers: int, load: float) -> float:
    """Probability of waiting in M/M/c, where load is per server and below 1."""
    if servers < 1 or not 0 < load < 1:
        raise ValueError("need servers >= 1 and 0 < load < 1; there is no steady state at 1 or above")
    a, blocking = servers * load, 1.0
    for k in range(1, servers + 1):       # Erlang B recursion avoids large factorials
        blocking = a * blocking / (k + a * blocking)
    return blocking / (1 - load * (1 - blocking))


def mmc_wait(servers: int, load: float, mean_service: float) -> float:
    return erlang_c(servers, load) * mean_service / (servers * (1 - load))


def mg1_wait(load: float, mean_service: float, scv: float) -> float:
    """Pollaczek-Khinchine. scv is variance / mean squared: 0 if constant, 1 if exponential."""
    if not 0 < load < 1:
        raise ValueError("need 0 < load < 1")
    return load * mean_service * (1 + scv) / (2 * (1 - load))
