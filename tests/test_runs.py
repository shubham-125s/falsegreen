from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from falsegreen import runs
from falsegreen.runs import new_run, write_summary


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


def test_only_changes_outside_runs_make_the_code_dirty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger and earlier runs grow during normal work; they are not code (D-036)."""

    def git(*args: str) -> None:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *who, *args], cwd=tmp_path, check=True, capture_output=True)

    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "ledger.jsonl").write_text("a\n")
    (tmp_path / "code.py").write_text("x = 1\n")
    git("init")
    git("add", ".")
    git("commit", "-m", "first")
    monkeypatch.chdir(tmp_path)
    assert len(runs.git_sha()) == 40
    (tmp_path / "runs" / "ledger.jsonl").write_text("a\nb\n")
    (tmp_path / "runs" / "new").mkdir()
    (tmp_path / "runs" / "new" / "config.yaml").write_text("k: 1\n")
    assert len(runs.git_sha()) == 40
    (tmp_path / "other.py").write_text("y = 1\n")
    assert runs.git_sha().endswith("-dirty")
