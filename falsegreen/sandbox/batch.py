"""Run independent jobs with a concurrency limit; one failure never aborts the batch (M2)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor


def workers_for(ncpu: int, mem_bytes: int, container_mem_bytes: int, cpus_each: float) -> int:
    """How many containers fit at once in the Docker VM, by memory and by CPU (at least 1)."""
    return max(1, min(mem_bytes // container_mem_bytes, int(ncpu // cpus_each)))


def run_batch[T, R](
    items: Sequence[T], fn: Callable[[T], R], workers: int
) -> list[tuple[T, R | None, str]]:
    """(item, result, "") on success, (item, None, reason) on failure; in input order."""

    def one(item: T) -> tuple[T, R | None, str]:
        try:
            return item, fn(item), ""
        except Exception as e:  # recorded with its reason; the batch goes on
            return item, None, f"{type(e).__name__}: {e}"[:500]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, items))
