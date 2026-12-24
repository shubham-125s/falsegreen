"""Loaders for SWE-bench Verified (HF parquet) and leaderboard submissions (see D-007)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import pyarrow.parquet as pq

from falsegreen.data.models import Candidate, Gold, Instance, Outcome


def _rows(parquet: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = pq.read_table(parquet).to_pylist()
    return rows


def load_instances(parquet: Path) -> list[Instance]:
    return [Instance.model_validate(r) for r in _rows(parquet)]


def load_gold(parquet: Path) -> dict[str, Gold]:
    return {g.instance_id: g for g in (Gold.model_validate(r) for r in _rows(parquet))}


def load_candidates(logs_dir: Path, submitter: str) -> list[Candidate]:
    """One candidate per `<logs_dir>/<instance_id>/patch.diff` (the patch the harness applied)."""
    return [
        Candidate(instance_id=p.parent.name, submitter=submitter, patch=p.read_text("utf-8"))
        for p in sorted(logs_dir.glob("*/patch.diff"))
    ]


def load_outcomes(results_json: Path, submitter: str, instance_ids: Iterable[str]) -> list[Outcome]:
    """Resolved flag from the leaderboard's results.json; instances with no patch are skipped."""
    results = json.loads(results_json.read_text("utf-8"))
    resolved = set(results["resolved"])
    missing = set(results.get("no_generation", []))
    return [
        Outcome(instance_id=i, submitter=submitter, resolved=i in resolved)
        for i in instance_ids
        if i not in missing
    ]
