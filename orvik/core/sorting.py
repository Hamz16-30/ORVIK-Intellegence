"""Nine hand-written sorting algorithms, stable multi-level sort, and instrumentation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, TypeVar

T = TypeVar("T")


@dataclass
class SortStats:
    algorithm: str
    size: int
    comparisons: int = 0
    moves: int = 0
    elapsed_ms: float = 0.0
    capped: bool = False
    note: str = ""


def _default_key(x: Any) -> Any:
    return x


def _is_less(a: Any, b: Any, reverse: bool, stats: SortStats) -> bool:
    stats.comparisons += 1
    return a > b if reverse else a < b


def _is_less_eq(a: Any, b: Any, reverse: bool, stats: SortStats) -> bool:
    stats.comparisons += 1
    return a >= b if reverse else a <= b


def bubble_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    arr = list(items)
    stats = SortStats(algorithm="bubble", size=len(arr))
    n = len(arr)
    for i in range(n):
        swapped = False
        for j in range(0, n - i - 1):
            if _is_less(key(arr[j + 1]), key(arr[j]), reverse, stats):
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
                stats.moves += 2
                swapped = True
        if not swapped:
            break
    return arr, stats


def selection_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    arr = list(items)
    stats = SortStats(algorithm="selection", size=len(arr))
    n = len(arr)
    for i in range(n):
        best = i
        best_k = key(arr[best])
        for j in range(i + 1, n):
            kj = key(arr[j])
            if _is_less(kj, best_k, reverse, stats):
                best = j
                best_k = kj
        if best != i:
            arr[i], arr[best] = arr[best], arr[i]
            stats.moves += 2
    return arr, stats


def insertion_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    arr = list(items)
    stats = SortStats(algorithm="insertion", size=len(arr))
    for i in range(1, len(arr)):
        cur = arr[i]
        cur_k = key(cur)
        j = i - 1
        while j >= 0 and _is_less(cur_k, key(arr[j]), reverse, stats):
            arr[j + 1] = arr[j]
            stats.moves += 1
            j -= 1
        arr[j + 1] = cur
        stats.moves += 1
    return arr, stats


def shell_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    arr = list(items)
    stats = SortStats(algorithm="shell", size=len(arr))
    n = len(arr)
    gap = n // 2
    while gap > 0:
        for i in range(gap, n):
            cur = arr[i]
            cur_k = key(cur)
            j = i
            while j >= gap and _is_less(cur_k, key(arr[j - gap]), reverse, stats):
                arr[j] = arr[j - gap]
                stats.moves += 1
                j -= gap
            arr[j] = cur
            stats.moves += 1
        gap //= 2
    return arr, stats


def merge_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    """Stable top-down merge sort. Time: O(n log n), Space: O(n)."""
    arr = list(items)
    stats = SortStats(algorithm="merge", size=len(arr))

    def _merge(left: list[T], right: list[T]) -> list[T]:
        out: list[T] = []
        i = 0
        j = 0
        while i < len(left) and j < len(right):
            if _is_less_eq(key(left[i]), key(right[j]), reverse, stats):
                out.append(left[i])
                i += 1
            else:
                out.append(right[j])
                j += 1
            stats.moves += 1
        while i < len(left):
            out.append(left[i])
            i += 1
            stats.moves += 1
        while j < len(right):
            out.append(right[j])
            j += 1
            stats.moves += 1
        return out

    def _sort(sub: list[T]) -> list[T]:
        if len(sub) <= 1:
            return sub
        mid = len(sub) // 2
        return _merge(_sort(sub[:mid]), _sort(sub[mid:]))

    return _sort(arr), stats


def quick_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    """Iterative 3-way quick sort with median-of-three pivot (avoids recursion limit & duplicates O(n^2))."""
    arr = list(items)
    stats = SortStats(algorithm="quick", size=len(arr))
    if len(arr) <= 1:
        return arr, stats

    stack: list[tuple[int, int]] = [(0, len(arr) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        mid = (lo + hi) // 2
        klo, kmid, khi = key(arr[lo]), key(arr[mid]), key(arr[hi])
        # Median-of-three selection
        if (klo <= kmid <= khi) or (khi <= kmid <= klo):
            pivot = kmid
        elif (kmid <= klo <= khi) or (khi <= klo <= kmid):
            pivot = klo
        else:
            pivot = khi

        lt = lo
        i = lo
        gt = hi
        while i <= gt:
            ki = key(arr[i])
            stats.comparisons += 1
            if (ki > pivot) if reverse else (ki < pivot):
                arr[lt], arr[i] = arr[i], arr[lt]
                stats.moves += 2
                lt += 1
                i += 1
            elif (ki < pivot) if reverse else (ki > pivot):
                stats.comparisons += 1
                arr[i], arr[gt] = arr[gt], arr[i]
                stats.moves += 2
                gt -= 1
            else:
                stats.comparisons += 1
                i += 1

        if lt - 1 > lo:
            stack.append((lo, lt - 1))
        if gt + 1 < hi:
            stack.append((gt + 1, hi))
    return arr, stats


def heap_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    """In-place binary heap sort. Time: O(n log n), Space: O(1) extra."""
    arr = list(items)
    stats = SortStats(algorithm="heap", size=len(arr))
    n = len(arr)

    def _sift_down(start: int, end: int) -> None:
        root = start
        while True:
            left = 2 * root + 1
            if left > end:
                break
            swap_idx = root
            if _is_less(key(arr[swap_idx]), key(arr[left]), reverse, stats):
                swap_idx = left
            right = left + 1
            if right <= end and _is_less(key(arr[swap_idx]), key(arr[right]), reverse, stats):
                swap_idx = right
            if swap_idx == root:
                break
            arr[root], arr[swap_idx] = arr[swap_idx], arr[root]
            stats.moves += 2
            root = swap_idx

    for start in range((n - 2) // 2, -1, -1):
        _sift_down(start, n - 1)
    for end in range(n - 1, 0, -1):
        arr[end], arr[0] = arr[0], arr[end]
        stats.moves += 2
        _sift_down(0, end - 1)
    return arr, stats


def counting_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    """Stable counting sort restricted to bounded non-negative/integer keys."""
    arr = list(items)
    stats = SortStats(algorithm="counting", size=len(arr))
    if len(arr) <= 1:
        return arr, stats
    keys = [int(key(x)) for x in arr]
    min_k = keys[0]
    max_k = keys[0]
    for k in keys[1:]:
        if k < min_k:
            min_k = k
        if k > max_k:
            max_k = k
    span = max_k - min_k + 1
    if span > 1_000_000:
        raise ValueError(f"counting_sort key range too large: {span}")
    counts = [0] * span
    for k in keys:
        counts[k - min_k] += 1
        stats.moves += 1
    for i in range(1, span):
        counts[i] += counts[i - 1]
    out: list[T] = [None] * len(arr)  # type: ignore[list-item]
    for i in range(len(arr) - 1, -1, -1):
        pos = counts[keys[i] - min_k] - 1
        counts[keys[i] - min_k] = pos
        out[pos] = arr[i]
        stats.moves += 1
    if reverse:
        out.reverse()
    return out, stats


def radix_sort(items: list[T], key: Callable[[T], Any] = _default_key, reverse: bool = False) -> tuple[list[T], SortStats]:
    """LSD base-10 stable radix sort restricted to non-negative integer keys."""
    arr = list(items)
    stats = SortStats(algorithm="radix", size=len(arr))
    if len(arr) <= 1:
        return arr, stats
    max_val = 0
    for x in arr:
        v = int(key(x))
        if v < 0:
            raise ValueError("radix_sort requires non-negative integer keys")
        if v > max_val:
            max_val = v
    exp = 1
    while max_val // exp > 0:
        buckets = [0] * 10
        out: list[T] = [None] * len(arr)  # type: ignore[list-item]
        for x in arr:
            digit = (int(key(x)) // exp) % 10
            buckets[digit] += 1
        for i in range(1, 10):
            buckets[i] += buckets[i - 1]
        for i in range(len(arr) - 1, -1, -1):
            digit = (int(key(arr[i])) // exp) % 10
            buckets[digit] -= 1
            out[buckets[digit]] = arr[i]
            stats.moves += 1
        arr = out
        exp *= 10
    if reverse:
        arr.reverse()
    return arr, stats


ALGORITHMS: dict[str, Callable[..., tuple[list[Any], SortStats]]] = {
    "bubble": bubble_sort,
    "selection": selection_sort,
    "insertion": insertion_sort,
    "shell": shell_sort,
    "merge": merge_sort,
    "quick": quick_sort,
    "heap": heap_sort,
    "counting": counting_sort,
    "radix": radix_sort,
}


def multi_level_sort(
    items: list[T],
    specs: list[tuple[Callable[[T], Any], bool]],
    algorithm: str = "merge",
) -> tuple[list[T], SortStats]:
    """Stable multi-level sort: applies specs from least-significant to most-significant key.

    Because merge_sort is stable, tie order from inner keys is preserved.
    """
    arr = list(items)
    total = SortStats(algorithm=algorithm, size=len(arr))
    sorter = merge_sort if algorithm not in ("merge", "insertion") else ALGORITHMS[algorithm]
    for key_fn, reverse in reversed(specs):
        arr, st = sorter(arr, key=key_fn, reverse=reverse)
        total.comparisons += st.comparisons
        total.moves += st.moves
    return arr, total
