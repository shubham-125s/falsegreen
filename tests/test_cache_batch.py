from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from falsegreen.sandbox.batch import run_batch, workers_for
from falsegreen.sandbox.cache import CachedSandbox
from falsegreen.sandbox.docker import RunResult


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


def test_key_changes_with_every_input(tmp_path: Path) -> None:
    sb = CachedSandbox(Counting(), tmp_path, "v1")
    base = sb.key("img", "s", 5)
    assert base == CachedSandbox(Counting(), tmp_path, "v1").key("img", "s", 5)
    others = {
        sb.key("img2", "s", 5),  # another instance
        sb.key("img", "s2", 5),  # another patch or test selection
        sb.key("img", "s", 6),  # another timeout
        CachedSandbox(Counting(), tmp_path, "v2").key("img", "s", 5),  # another harness
    }
    assert base not in others and len(others) == 4


class Slow(Counting):
    def __init__(self) -> None:
        super().__init__()
        self.lock = threading.Lock()

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        time.sleep(0.01)  # let threads overlap inside run()
        with self.lock:
            return super().run(image, script, timeout_s)


def test_counts_and_entries_stay_exact_under_threads(tmp_path: Path) -> None:
    sb = CachedSandbox(Slow(), tmp_path, "v1")
    scripts = [f"s{i % 20}" for i in range(400)]  # 20 keys, each requested 20 times
    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda s: sb.run("img", s, 5), scripts))
    assert sb.hits + sb.misses == 400
    assert sb.misses == len(sb.run_seconds)
    assert {r.log for r in results} == {f"ran s{i}" for i in range(20)}
    assert len(list(tmp_path.glob("*.json.gz"))) == 20
    assert not list(tmp_path.glob("*.tmp"))  # same-key writers never share a temp file
    for i in range(20):  # every entry is a whole, valid result
        assert CachedSandbox(Counting(), tmp_path, "v1").run("img", f"s{i}", 5).log == f"ran s{i}"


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
