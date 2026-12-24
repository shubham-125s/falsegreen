"""Hard rule 1: no stage can reach gold data, directly or through another module."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

STAGES = Path(__file__).resolve().parents[1] / "falsegreen" / "stages"
GOLD_MODULES = [
    "falsegreen.data.labels",
    "falsegreen.data.pilot",
    "falsegreen.data.recheck",
    "falsegreen.data.swebench",
    "falsegreen.data.leaderboard",
    "falsegreen.data.split",
    "falsegreen.eval",
]
GOLD_NAMES = {
    "Gold", "Outcome", "load_gold", "load_outcomes", "fail_to_pass", "pass_to_pass",
    "FAIL_TO_PASS", "PASS_TO_PASS", "test_patch", "eval_script", "importlib", "__import__",
}  # fmt: skip


def names_used(source: str) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, ast.alias):
            out.update(node.name.split("."))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.add(node.value)
    return out


def test_no_stage_names_a_gold_field() -> None:
    files = sorted(STAGES.glob("**/*.py"))
    assert len(files) >= 4
    assert {f.name: names_used(f.read_text("utf-8")) & GOLD_NAMES for f in files} == {
        f.name: set() for f in files
    }


def test_the_scan_catches_a_gold_import() -> None:
    assert names_used("from falsegreen.data.models import Gold") & GOLD_NAMES
    assert names_used("x.test_patch") & GOLD_NAMES


def test_importing_the_stages_loads_no_gold_module() -> None:
    modules = [f"falsegreen.stages.{p.stem}" for p in STAGES.glob("*.py") if p.stem != "__init__"]
    code = (
        f"import sys, importlib\nfor m in {modules!r}: importlib.import_module(m)\n"
        f"bad = [m for m in sys.modules if m.startswith(tuple({GOLD_MODULES!r}))]\n"
        "print(bad); sys.exit(bool(bad))"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stdout + res.stderr
