from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# final.py and held_out_labels.py read it; split.py writes the file once (open mode "x").
ALLOWED = {
    Path("falsegreen/eval/final.py"),
    Path("falsegreen/data/split.py"),
    Path("falsegreen/data/held_out_labels.py"),  # labels the held-out set, blind (M7)
    Path("tests/test_held_out.py"),  # checks that job's list against the files
}
# the held-out job's reader and label table: only these may name them (D-056)
HELD_OUT_READERS = ALLOWED | {Path("config/labels_held_out.yaml")}
SKIP_DIRS = {".venv", ".git", "data", "runs", ".mypy_cache", ".ruff_cache", ".pytest_cache"}


def _code_files() -> list[Path]:
    exts = {".py", ".ps1", ".sh", ".yaml", ".yml", ".toml", ".ipynb", ".cfg"}
    return [
        p.relative_to(ROOT)
        for p in ROOT.rglob("*")
        if p.suffix in exts
        and p.is_file()
        and p.relative_to(ROOT).parts[0] not in SKIP_DIRS
        and p.name != "Makefile"
    ] + [Path("Makefile")]


def test_only_final_eval_touches_the_test_split() -> None:
    # also the split folder: a glob, f-string or config value would dodge the first needle
    needles = ("test" + "_ids", "split" + "s")  # split so this file does not match itself
    offenders = [
        str(p)
        for p in _code_files()
        if p not in ALLOWED
        and any(n in (ROOT / p).read_text("utf-8", errors="ignore") for n in needles)
    ]
    assert offenders == []


def test_the_scan_covers_every_test_split_file() -> None:
    folder = ROOT / "data" / ("split" + "s")
    held_out = [
        p.name for p in folder.glob("*.txt") if "dev" not in p.name and "pilot" not in p.name
    ]
    assert held_out and all(name.startswith("test" + "_ids") for name in held_out)


def test_leakage_scan_sees_the_package() -> None:
    files = _code_files()
    assert Path("falsegreen/data/swebench.py") in files
    assert Path("tests/test_data.py") in files


def test_only_the_held_out_job_and_final_eval_name_its_reader_and_labels() -> None:
    needles = ("held_out" + "_ids", "held_out" + "_labels", "held_out" + ".csv")
    offenders = [
        str(p)
        for p in _code_files()
        if p not in HELD_OUT_READERS
        and p != Path("tests/test_leakage.py")
        and any(n in (ROOT / p).read_text("utf-8", errors="ignore") for n in needles)
    ]
    assert offenders == []
