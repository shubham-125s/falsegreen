from __future__ import annotations

import json
import urllib.error
from pathlib import Path

import pytest

from falsegreen.data import leaderboard as lb

META_S3 = "assets:\n  logs: s3://swe-bench-submissions/verified/e1/logs\n"
META_GH = "assets:\n  logs: https://github.com/x/e2/tree/main/logs\n"


class FakeWeb:
    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url not in self.pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)  # type: ignore[arg-type]
        return self.pages[url]


@pytest.fixture
def web() -> FakeWeb:
    raw = lb.RAW
    return FakeWeb(
        {
            lb.ENTRIES_API: json.dumps([{"name": n} for n in ("e1", "e2", "e3", "e4")]).encode(),
            f"{raw}/e1/metadata.yaml": META_S3.encode(),
            f"{raw}/e3/metadata.yml": META_S3.replace("e1", "e3").encode(),
            f"{raw}/e2/metadata.yaml": META_GH.encode(),
            f"{raw}/e1/results/results.json": json.dumps({"resolved": ["a-1", "a-2"]}).encode(),
            f"{raw}/e3/per_instance_details.json": json.dumps(
                {"a-3": {"resolved": True}, "a-1": {"resolved": False}}
            ).encode(),
            f"{lb.S3}/verified/e1/logs/a-1/patch.diff": b"diff a-1",
        }
    )


def test_only_s3_hosted_entries_are_used(tmp_path: Path, web: FakeWeb) -> None:
    # e3 uses the .yml spelling; e4 has no metadata at all
    assert lb.s3_entries(tmp_path, web) == {"e1": "verified/e1/logs", "e3": "verified/e3/logs"}


def test_plausible_candidates_are_resolved_ids_in_scope(tmp_path: Path, web: FakeWeb) -> None:
    # e3 has no results.json: its per_instance_details.json is used instead
    pool = lb.plausible(tmp_path, ["a-1", "a-3", "a-9"], web)
    assert pool == {"a-1": ["e1"], "a-3": ["e3"], "a-9": []}


def test_downloads_are_cached(tmp_path: Path, web: FakeWeb) -> None:
    [cand] = lb.candidates(tmp_path, "a-1", ["e1"], web)
    assert (cand.instance_id, cand.submitter, cand.patch) == ("a-1", "e1", "diff a-1")
    n = len(web.calls)
    lb.candidates(tmp_path, "a-1", ["e1"], web)
    assert len(web.calls) == n
