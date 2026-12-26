"""Tests for Phase 5 sorting algorithms and benchmark runner."""

from __future__ import annotations

import random

from orvik.bench.sort_bench import run_sorting_benchmarks
from orvik.core.sorting import ALGORITHMS, counting_sort, multi_level_sort, radix_sort


def test_all_9_sorts_match_builtin_on_multiple_distributions():
    rng = random.Random(123)
    datasets = {
        "empty": [],
        "single": [7],
        "random": [rng.randint(0, 500) for _ in range(120)],
        "sorted": list(range(80)),
        "reversed": list(range(80, 0, -1)),
        "repeated": [rng.randint(0, 5) for _ in range(120)],
    }
    for name, fn in ALGORITHMS.items():
        for dist_name, data in datasets.items():
            expected_asc = sorted(data)
            expected_desc = sorted(data, reverse=True)
            got_asc, st = fn(data)
            got_desc, _ = fn(data, reverse=True)
            assert got_asc == expected_asc, f"{name} failed asc on {dist_name}"
            assert got_desc == expected_desc, f"{name} failed desc on {dist_name}"
            assert st.size == len(data)


def test_stable_multi_level_sort():
    rows = [
        {"city": "Berlin", "score": 80, "name": "B"},
        {"city": "Munich", "score": 90, "name": "M"},
        {"city": "Berlin", "score": 80, "name": "A"},
        {"city": "Berlin", "score": 95, "name": "C"},
    ]
    sorted_rows, _ = multi_level_sort(
        rows,
        specs=[(lambda r: r["score"], True), (lambda r: r["name"], False)],
        algorithm="merge",
    )
    assert [r["name"] for r in sorted_rows] == ["C", "M", "A", "B"]


def test_counting_and_radix_key_guards():
    try:
        radix_sort([-5, 1, 2])
        assert False, "Expected ValueError for negative radix key"
    except ValueError:
        pass
    try:
        counting_sort([0, 2_000_000])
        assert False, "Expected ValueError for oversized counting range"
    except ValueError:
        pass


def test_benchmark_runner_applies_quadratic_cap():
    res = run_sorting_benchmarks(
        sizes=[50, 300],
        distributions=["random"],
        repeats=2,
        algorithms=["bubble", "merge", "quick"],
        quadratic_cap=100,
    )
    capped = [r for r in res if r["algorithm"] == "bubble" and r["size"] == 300]
    assert len(capped) == 1 and capped[0]["capped"] is True
    merge_ok = [r for r in res if r["algorithm"] == "merge" and r["size"] == 300]
    assert len(merge_ok) == 1 and merge_ok[0]["capped"] is False and merge_ok[0]["median_ms"] >= 0
