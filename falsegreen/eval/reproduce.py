"""Rebuild the dev H1 table and the M7 test table from committed predictions (M8).

Run: `uv run python -m falsegreen.eval.reproduce` (or `make reproduce`). Needs only a fresh clone:
no container cache, no Docker, no model call. For every run below it recomputes the metrics, the
bootstrap intervals and the comparisons from `outputs/predictions.csv` and `outputs/labels.csv`,
in a temporary copy, and checks every table line against the committed report. Exits 1 on any
difference. Rerunning the stages themselves needs the container cache or a machine (README).
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from falsegreen.eval.compare import comparison
from falsegreen.eval.report import write_report

DEV_BASE = Path("runs/20261214T174345Z-deae51")  # B0 on dev (RESULTS, H1 on dev)
DEV_OTHERS = [
    Path("runs/20261216T022615Z-ef87b5"),  # stages 1-2
    Path("runs/20261216T022802Z-421ef6"),  # stage 1
    Path("runs/20261216T022907Z-48a671"),  # stage 2
]
DEV_COMPARISON = Path("runs/20261216T032434Z-0149a8/report/comparison.md")
TEST_RUN = Path("runs/20261224T063428Z-40bb20")  # the single M7 run
TEST_SYSTEMS = ["b0", "stages12", "stage1", "stage2"]


def table(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("|")]


def check(label: str, got: str, want: Path) -> list[str]:
    g, w = table(got), table(want.read_text("utf-8"))
    if g == w:
        print(f"ok  {label}: {len(g)} table lines identical ({want})")
        return []
    diff = [f"  - {a}\n  + {b}" for a, b in zip(w, g, strict=False) if a != b]
    return [f"{label}: differs from {want} ({len(w)} lines, rebuilt {len(g)})", *diff]


def evals(runs: list[Path], names: list[str], cfg_of: Any, tmp: Path) -> dict[Path, str]:
    """Rebuild each eval's report in a copy; returns copy -> verifier name."""
    out = {}
    for run, name in zip(runs, names, strict=True):
        copy = tmp / run.as_posix().replace("/", "_")
        shutil.copytree(run / "outputs", copy / "outputs")
        write_report(copy, cfg_of(run), name)
        out[copy] = name
    return out


def main() -> None:
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)

        def own(run: Path) -> dict[str, Any]:
            cfg: dict[str, Any] = yaml.safe_load((run / "config.yaml").read_text("utf-8"))
            return cfg

        dev = [DEV_BASE, *DEV_OTHERS]
        dev_names = [own(r)["verifier"] for r in dev]
        built = evals(dev, dev_names, own, tmp / "dev")
        for (copy, name), run in zip(built.items(), dev, strict=True):
            errors += check(
                f"dev {name}",
                (copy / "report" / "report.md").read_text("utf-8"),
                run / "report" / "report.md",
            )
        cfg = own(DEV_BASE)
        base, *others = built
        text, _ = comparison(built, base, others, cfg, "dev")
        errors += check("dev comparison", text, DEV_COMPARISON)

        test_cfg = own(TEST_RUN)
        subs = [TEST_RUN / "systems" / n for n in TEST_SYSTEMS]
        built = evals(subs, TEST_SYSTEMS, lambda _: test_cfg, tmp / "test")
        for (copy, name), sub in zip(built.items(), subs, strict=True):
            errors += check(
                f"test {name}",
                (copy / "report" / "report.md").read_text("utf-8"),
                sub / "report" / "report.md",
            )
        base, *others = built
        text, _ = comparison(built, base, others, test_cfg, "test")
        errors += check("test comparison", text, TEST_RUN / "report" / "comparisons.md")
    if errors:
        print("\n".join(errors))
        raise SystemExit("reproduction differs from the committed runs")
    print("reproduced: every table line matches the committed runs")


if __name__ == "__main__":
    main()
