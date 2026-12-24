"""Other patches for the consensus signal: drawn blind to their official result."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from falsegreen.data import leaderboard as lb
from falsegreen.data.models import Candidate
from falsegreen.eval.peers import PeerPool
from tests.test_leaderboard import FakeWeb


def web(patches: dict[str, str]) -> FakeWeb:
    pages = {lb.ENTRIES_API: json.dumps([{"name": n} for n in patches]).encode()}
    for n, text in patches.items():
        meta = f"assets:\n  logs: s3://swe-bench-submissions/v/{n}/logs\n"
        pages[f"{lb.RAW}/{n}/metadata.yaml"] = meta.encode()
        if text != "missing":
            pages[f"{lb.S3}/v/{n}/logs/a-1/patch.diff"] = text.encode()
    return FakeWeb(pages)


def cand(patch: str) -> Candidate:
    return Candidate(instance_id="a-1", submitter="me", patch=patch)


MANY = {f"e{i}": f"patch {i}\n" for i in range(12)}


def test_the_official_result_is_never_read(tmp_path: Path) -> None:
    w = web(MANY)
    assert len(PeerPool(tmp_path, 5, 1, w).peers("a-1", cand("mine"))) == 5
    assert not [u for u in w.calls if "results" in u or "per_instance" in u]


def test_duplicates_empty_and_missing_patches_are_skipped(tmp_path: Path) -> None:
    w = web({"e1": "p\n", "e2": "index 12..34\np  \n", "e3": " \n", "e4": "missing", "e5": "q\n"})
    got = PeerPool(tmp_path, 5, 1, w).peers("a-1", cand("mine"))
    assert sorted(c.patch.split()[-1] for c in got) == ["p", "q"]


def test_the_candidate_never_votes_on_itself(tmp_path: Path) -> None:
    pool = PeerPool(tmp_path, 5, 1, web(MANY))
    everyone = pool.peers("a-1", cand("mine"))
    twin = cand("index 1..2\n" + everyone[0].patch)
    others = pool.peers("a-1", twin)
    assert everyone[0] not in others and len(others) == 5
    assert others[:4] == everyone[1:]  # the rest of the draw is unchanged


def test_the_draw_is_seeded_and_does_not_depend_on_the_order_of_calls(tmp_path: Path) -> None:
    a = PeerPool(tmp_path / "a", 5, 1, web(MANY)).peers("a-1", cand("mine"))
    b = PeerPool(tmp_path / "b", 5, 1, web(MANY)).peers("a-1", cand("mine"))
    c = PeerPool(tmp_path / "a", 5, 2, web(MANY)).peers("a-1", cand("mine"))
    assert a == b != c


def test_the_entry_list_is_read_once_per_draw(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads = []
    real = lb.s3_entries

    def counted(cache: Path, get: lb.Fetch = lb.http_get) -> dict[str, str]:
        reads.append(1)
        return real(cache, get)

    monkeypatch.setattr(lb, "s3_entries", counted)
    PeerPool(tmp_path, 5, 1, web(MANY)).peers("a-1", cand("mine"))
    assert len(reads) == 1


def test_more_draws_only_add_patches_at_the_end(tmp_path: Path) -> None:
    few = PeerPool(tmp_path, 5, 1, web(MANY)).peers("a-1", cand("mine"))
    more = PeerPool(tmp_path, 9, 1, web(MANY)).peers("a-1", cand("mine"))
    assert len(more) == 9 and more[:5] == few
