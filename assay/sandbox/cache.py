"""Content-addressed result cache for sandbox runs (M2).

Key = sha256(harness version, image, timeout, script). The image names the instance, and the
script holds the patch and the test selection, so this is (instance, patch, tests, harness).
One gzip file per key, written atomically, so parallel workers and killed runs never leave a
half-written entry.
"""

from __future__ import annotations

import gzip
import hashlib
import os
from collections.abc import Callable
from pathlib import Path

from assay.sandbox.docker import RunResult, Sandbox


class CachedSandbox:
    """Caches only runs that `keep` accepts, so infrastructure failures are retried next time."""

    def __init__(
        self,
        inner: Sandbox,
        cache: Path,
        version: str,
        keep: Callable[[RunResult], bool] = lambda r: True,
    ) -> None:
        self.inner, self.cache, self.version, self.keep = inner, cache, version, keep
        self.hits = self.misses = 0
        self.run_seconds: list[float] = []  # executed (non-cached) runs only

    def key(self, image: str, script: str, timeout_s: int) -> str:
        raw = f"{self.version}\n{image}\n{timeout_s}\n{script}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        path = self.cache / f"{self.key(image, script, timeout_s)}.json.gz"
        if path.exists():
            self.hits += 1
            return RunResult.model_validate_json(gzip.decompress(path.read_bytes()))
        self.misses += 1
        res = self.inner.run(image, script, timeout_s)
        self.run_seconds.append(res.seconds)
        if self.keep(res):
            self.cache.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(gzip.compress(res.model_dump_json().encode()))
            os.replace(tmp, path)
        return res
