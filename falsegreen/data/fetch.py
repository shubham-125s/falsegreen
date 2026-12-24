"""Download the pinned SWE-bench Verified file (D-007) and check it byte for byte.

Run: `uv run python -m falsegreen.data.fetch`. Needed once per machine: data/raw/ is gitignored.
Leaderboard patches and logs need no step: falsegreen.data.leaderboard fetches them on first use.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

from falsegreen.data.leaderboard import http_get

REV = "78f471bf655a3137b2e8a75af1501690ec009ec3"
URL = (
    "https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/resolve/"
    f"{REV}/data/test-00000-of-00001.parquet"
)
SHA256 = "030cfd7f2a704c4c0226e7f104c725a3b41230b1d3517f9c915ad7ea5be3fa25"
DEST = Path(f"data/raw/swebench_verified_{REV}.parquet")


def fetch(dest: Path = DEST, get: Callable[[str], bytes] = http_get) -> Path:
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == SHA256:
        return dest
    body = get(URL)
    got = hashlib.sha256(body).hexdigest()
    if got != SHA256:  # never use a file that is not the pinned one
        raise ValueError(f"{URL} has sha256 {got}, expected {SHA256}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(body)
    tmp.replace(dest)
    return dest


if __name__ == "__main__":
    print(fetch())
