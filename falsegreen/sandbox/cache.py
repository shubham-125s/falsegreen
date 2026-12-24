"""Content-addressed result cache for sandbox runs (M2).

Key = sha256(harness version, image, timeout, script). The image names the instance, and the
script holds the patch and the test selection, so this is (instance, patch, tests, harness).
One gzip file per key, written atomically, so parallel workers and killed runs never leave a
half-written entry. Within one process, requests for the same key are serialized (the second
waits and then hits), and the hit/miss counters are updated under a lock.
"""

from __future__ import annotations

import gzip
import hashlib
import os
import threading
from collections.abc import Callable
from pathlib import Path

from falsegreen.sandbox.docker import RunResult, Sandbox


class CachedSandbox:
    """Caches only runs that `keep` accepts, so infrastructure failures are retried next time."""

    def __init__(
        self,
        inner: Sandbox,
        cache: Path,
        version: str | Callable[[str], str],  # of the harness; may depend on the image
        keep: Callable[[RunResult], bool] = lambda r: True,
    ) -> None:
        self.inner, self.cache, self.version, self.keep = inner, cache, version, keep
        self.hits = self.misses = 0
        self.run_seconds: list[float] = []  # executed (non-cached) runs only
        self._lock = threading.Lock()  # guards the counters and the per-key lock table
        self._key_locks: dict[str, threading.Lock] = {}

    def key(self, image: str, script: str, timeout_s: int) -> str:
        version = self.version if isinstance(self.version, str) else self.version(image)
        raw = f"{version}\n{image}\n{timeout_s}\n{script}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        key = self.key(image, script, timeout_s)
        path = self.cache / f"{key}.json.gz"
        with self._lock:
            key_lock = self._key_locks.setdefault(key, threading.Lock())
        with key_lock:
            if path.exists():
                with self._lock:
                    self.hits += 1
                return RunResult.model_validate_json(gzip.decompress(path.read_bytes()))
            with self._lock:
                self.misses += 1
            res = self.inner.run(image, script, timeout_s)
            with self._lock:
                self.run_seconds.append(res.seconds)
            if self.keep(res):
                self.cache.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
                tmp.write_bytes(gzip.compress(res.model_dump_json().encode()))
                os.replace(tmp, path)
            return res
