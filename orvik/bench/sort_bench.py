"""Median sorting benchmark runner with quadratic algorithm safety caps."""

from __future__ import annotations

import random
import statistics
import time
from typing import Any

from orvik.core.sorting import ALGORITHMS


QUADRATIC_CAP = 2000


def generate_dataset(size: int, distribution: str, seed: int = 42) -> list[int]:
    rng = random.Random(seed)
    if distribution == "random":
        return [rng.randint(0, max(10, size)) for _ in range(size)]
    if distribution == "sorted":
        return list(range(size))
    if distribution == "reversed":
        return list(range(size, 0, -1))
    if distribution == "repeated":
        return [rng.randint(0, 10) for _ in range(size)]
    raise ValueError(f"Unknown distribution: {distribution}")


def run_sorting_benchmarks(
    sizes: list[int] | None = None,
    distributions: list[str] | None = None,
    repeats: int = 3,
    algorithms: list[str] | None = None,
    quadratic_cap: int = QUADRATIC_CAP,
) -> list[dict[str, Any]]:
    sizes = sizes or [250, 1000, 3000]
    distributions = distributions or ["random", "sorted", "reversed", "repeated"]
    algorithms = algorithms or list(ALGORITHMS.keys())
    results: list[dict[str, Any]] = []

    for size in sizes:
        for dist in distributions:
            data = generate_dataset(size, dist)
            for name in algorithms:
                if name in ("bubble", "selection", "insertion") and size > quadratic_cap:
                    results.append(
                        {
                            "algorithm": name,
                            "size": size,
                            "distribution": dist,
                            "median_ms": None,
                            "comparisons": None,
                            "moves": None,
                            "capped": True,
                            "note": f"Capped above {quadratic_cap} items (O(n^2)).",
                        }
                    )
                    continue
                fn = ALGORITHMS[name]
                times: list[float] = []
                comps = 0
                moves = 0
                for _ in range(max(1, repeats)):
                    t0 = time.perf_counter()
                    _, st = fn(data)
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    times.append(elapsed)
                    comps = st.comparisons
                    moves = st.moves
                results.append(
                    {
                        "algorithm": name,
                        "size": size,
                        "distribution": dist,
                        "median_ms": round(statistics.median(times), 3),
                        "comparisons": comps,
                        "moves": moves,
                        "capped": False,
                        "note": "",
                    }
                )
    return results
