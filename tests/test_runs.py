from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from assay import runs
from assay.runs import new_run, write_summary


def test_new_run_writes_the_convention(tmp_path: Path) -> None:
    run_dir = new_run({"stage": "smoke", "k": 2}, seed=7, root=tmp_path)

    assert run_dir.parent == tmp_path
    assert yaml.safe_load((run_dir / "config.yaml").read_text()) == {"stage": "smoke", "k": 2}
    assert (run_dir / "seed").read_text().strip() == "7"
    assert (run_dir / "git_sha").read_text().strip()
    assert (run_dir / "outputs").is_dir()


def test_run_ids_are_unique(tmp_path: Path) -> None:
    assert new_run({}, seed=0, root=tmp_path) != new_run({}, seed=0, root=tmp_path)


def test_summary_is_written_once(tmp_path: Path) -> None:
    run_dir = new_run({}, seed=0, root=tmp_path)
    write_summary(run_dir, {"accuracy": 0.5})
    assert json.loads((run_dir / "summary.json").read_text()) == {"accuracy": 0.5}
    with pytest.raises(FileExistsError):
        write_summary(run_dir, {"accuracy": 0.9})


def test_git_sha_is_read_before_the_run_writes_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Otherwise the run's own config.yaml marks every run "-dirty".
    seen: list[list[Path]] = []

    def fake_sha() -> str:
        seen.append(list(tmp_path.rglob("*")))
        return "abc"

    monkeypatch.setattr(runs, "git_sha", fake_sha)
    run_dir = runs.new_run({}, seed=1, root=tmp_path)
    assert seen == [[]]
    assert (run_dir / "git_sha").read_text().strip() == "abc"
