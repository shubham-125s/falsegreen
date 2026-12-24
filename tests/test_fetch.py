from __future__ import annotations

from pathlib import Path

import pytest

from falsegreen.data import fetch as f


def test_fetch_rejects_a_file_that_is_not_the_pinned_one(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="sha256"):
        f.fetch(tmp_path / "x.parquet", get=lambda url: b"not the dataset")
    assert not (tmp_path / "x.parquet").exists()


def test_fetch_skips_the_download_when_the_file_is_already_right(tmp_path: Path) -> None:
    dest = tmp_path / "x.parquet"
    real = f.DEST.read_bytes() if f.DEST.exists() else None
    if real is None:
        pytest.skip("pinned dataset not downloaded on this machine")
    dest.write_bytes(real)

    def no_network(url: str) -> bytes:
        raise AssertionError("must not download")

    assert f.fetch(dest, get=no_network) == dest
