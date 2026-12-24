"""runs/<id>/ convention: config.yaml, git_sha, seed, outputs/, summary.json. Never overwritten."""

from __future__ import annotations

import json
import random
import secrets
import subprocess
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml


def git_sha() -> str:
    """HEAD commit, suffixed with -dirty when anything outside runs/ has uncommitted changes.

    runs/ holds outputs and the ledger, which grow during normal work and are not code."""
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    ).stdout.strip()
    if not sha:
        return "no-commit"
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", ".", ":(exclude)runs"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return f"{sha}-dirty" if status.strip() else sha


def new_run(config: Mapping[str, Any], seed: int, root: Path = Path("runs")) -> Path:
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"
    sha = git_sha()  # before writing: the run's own files would mark the tree dirty
    run_dir = root / run_id
    (run_dir / "outputs").mkdir(parents=True)  # fails if the run id already exists
    (run_dir / "config.yaml").write_text(yaml.safe_dump(dict(config), sort_keys=True))
    (run_dir / "git_sha").write_text(sha + "\n")
    (run_dir / "seed").write_text(f"{seed}\n")
    random.seed(seed)
    return run_dir


def write_summary(run_dir: Path, summary: Mapping[str, Any]) -> None:
    with (run_dir / "summary.json").open("x", encoding="utf-8") as f:
        json.dump(dict(summary), f, indent=2, sort_keys=True)
