"""Plausible candidate patches from S3-hosted SWE-bench Verified leaderboard entries (D-007).

Every download is cached under `cache` (default data/raw/experiments), so reruns make no requests.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

import yaml

from falsegreen.data.models import Candidate

EXPERIMENTS_SHA = "40f164d5b8f1d249bf95a6df8b74b577fd8e519d"
ENTRIES_API = (
    "https://api.github.com/repos/SWE-bench/experiments/contents/evaluation/verified"
    f"?ref={EXPERIMENTS_SHA}"
)
RAW = (
    f"https://raw.githubusercontent.com/SWE-bench/experiments/{EXPERIMENTS_SHA}/evaluation/verified"
)
S3 = "https://swe-bench-submissions.s3.amazonaws.com"
S3_PREFIX = "s3://swe-bench-submissions/"

Fetch = Callable[[str], bytes]


def http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "assay-research"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body: bytes = resp.read()
    return body


def _cached(cache: Path, rel: str, url: str, get: Fetch, *alt_urls: str) -> bytes | None:
    """File body, downloaded once; None if every url gives 404 (cached too: sources are pinned)."""
    path = cache / rel
    missing = path.with_name(path.name + ".404")
    if missing.exists():
        return None
    if not path.exists():
        for u in (url, *alt_urls):
            try:
                body = get(u)
                break
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
        else:
            missing.parent.mkdir(parents=True, exist_ok=True)
            missing.touch()
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(body)
        tmp.replace(path)
    return path.read_bytes()


def s3_entries(cache: Path, get: Fetch = http_get) -> dict[str, str]:
    """Entry name -> S3 key prefix of its logs, for entries whose logs live in the public bucket."""
    listing = _cached(cache, "entries.json", ENTRIES_API, get)
    assert listing is not None, ENTRIES_API
    out = {}
    for name in sorted(e["name"] for e in json.loads(listing)):
        url = f"{RAW}/{name}/metadata"
        body = _cached(cache, f"{name}/metadata.yaml", url + ".yaml", get, url + ".yml")
        meta = yaml.safe_load(body) if body else None
        logs = str(((meta or {}).get("assets") or {}).get("logs", ""))
        if logs.startswith(S3_PREFIX):
            out[name] = logs.removeprefix(S3_PREFIX).rstrip("/")
    return out


def _resolved(cache: Path, name: str, get: Fetch) -> set[str]:
    """Officially resolved ids: results/results.json, else per_instance_details.json, else none."""
    body = _cached(cache, f"{name}/results.json", f"{RAW}/{name}/results/results.json", get)
    if body is not None:
        return set(json.loads(body)["resolved"])
    url = f"{RAW}/{name}/per_instance_details.json"
    body = _cached(cache, f"{name}/per_instance_details.json", url, get)
    details = json.loads(body) if body else {}
    return {iid for iid, d in details.items() if d.get("resolved") is True}


def plausible(
    cache: Path, instance_ids: Iterable[str], get: Fetch = http_get
) -> dict[str, list[str]]:
    """Instance id -> entries whose official result for it is resolved."""
    pool: dict[str, list[str]] = {i: [] for i in instance_ids}
    for name in s3_entries(cache, get):
        resolved = _resolved(cache, name, get)
        for iid in pool:
            if iid in resolved:
                pool[iid].append(name)
    return pool


def candidates(
    cache: Path,
    instance_id: str,
    entries: Iterable[str],
    get: Fetch = http_get,
    logs: Mapping[str, str] | None = None,
) -> list[Candidate]:
    """`logs`: the result of `s3_entries`, if the caller has it (reading it takes 0.4 s)."""
    if logs is None:
        logs = s3_entries(cache, get)
    out = []
    for name in entries:
        rel = f"{name}/logs/{instance_id}/patch.diff"
        body = _cached(cache, rel, f"{S3}/{logs[name]}/{instance_id}/patch.diff", get)
        if body is None:
            continue
        out.append(Candidate(instance_id=instance_id, submitter=name, patch=body.decode("utf-8")))
    return out
