from __future__ import annotations

from pathlib import Path

from assay.sandbox.batch import run_batch, workers_for
from assay.sandbox.cache import CachedSandbox
from assay.sandbox.docker import RunResult


class Counting:
    def __init__(self) -> None:
        self.scripts: list[str] = []

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        self.scripts.append(script)
        return RunResult(log=f"ran {script}", exit_code=0, timed_out=False, seconds=2.0)


def test_same_run_twice_is_identical_and_the_second_is_a_hit(tmp_path: Path) -> None:
    inner = Counting()
    sb = CachedSandbox(inner, tmp_path, "v1")
    a = sb.run("img", "s\n# assay rep 0\n", 5)
    assert sb.run("img", "s\n# assay rep 0\n", 5) == a
    sb.run("img", "s\n# assay rep 1\n", 5)  # another rep is another run
    assert (sb.hits, sb.misses, len(inner.scripts)) == (1, 2, 2)
    assert sb.run_seconds == [2.0, 2.0]
    # a fresh process sees the same entries; another harness version does not
    assert CachedSandbox(Counting(), tmp_path, "v1").run("img", "s\n# assay rep 0\n", 5) == a
    other = Counting()
    CachedSandbox(other, tmp_path, "v2").run("img", "s\n# assay rep 0\n", 5)
    assert len(other.scripts) == 1
    assert not list(tmp_path.glob("*.tmp"))


def test_rejected_runs_are_not_cached(tmp_path: Path) -> None:
    inner = Counting()
    sb = CachedSandbox(inner, tmp_path, "v1", keep=lambda r: False)
    sb.run("img", "s", 5)
    sb.run("img", "s", 5)
    assert len(inner.scripts) == 2 and sb.hits == 0


def test_one_failure_never_aborts_the_batch() -> None:
    def fn(x: int) -> int:
        if x == 2:
            raise RuntimeError("docker pull img failed")
        return x * 10

    got = run_batch([1, 2, 3], fn, workers=2)
    assert got == [(1, 10, ""), (2, None, "RuntimeError: docker pull img failed"), (3, 30, "")]


def test_workers_fit_memory_and_cpu() -> None:
    gib = 1024**3
    assert workers_for(12, 3 * gib, 2 * gib, 2.0) == 1  # this laptop: memory-bound
    assert workers_for(4, 64 * gib, 2 * gib, 2.0) == 2  # cpu-bound
    assert workers_for(1, 1 * gib, 2 * gib, 2.0) == 1  # never zero
