"""The single M7 run on the test split (pre-registration, Hypotheses; D-015, D-057).

Usage: `uv run python -m assay.eval.final` (config/final.yaml). It runs once: it refuses a tree
with uncommitted changes, and any earlier final run. Every system is scored from the committed
test stage runs that config/verifier_test.yaml names (replays at max_usd 0, so no model call is
paid here), then compared with the pre-registered baselines; the rule decides H1 to H3.

Calibration (D-057, Platt): every combiner is an L2 logistic regression fitted on dev, and the
cascade's escalated pairs use the judge's P(wrong) recalibrated with one slope and one
intercept. Both are Platt scaling, so no further step comes after them. B1 is used as stated.

Writes runs/<id>/systems/<system>/ (one eval run each, with its report) and
runs/<id>/report/comparisons.md; summary.json holds the three decisions.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Any

import yaml

from assay.eval import verifiers as v
from assay.eval.compare import comparison
from assay.eval.report import write_report
from assay.eval.run import PairLoader, dev_pair_loader, run_eval
from assay.runs import git_sha, new_run, write_summary

HYPOTHESES = ("h1", "h2", "h3")
LABELS = Path("data/labels/held_out.csv")  # written by assay.data.held_out_labels only

# baseline -> systems compared with it; the pairs of compare.HYPOTHESES are primary
GROUPS = {
    "b0": ["stages12", "stage1", "stage2", "stage3"],
    "stages12": ["stages123", "stages12_change", "stages12_consensus", "stages12_issue"],
    "b1": ["cascade", "judge_cal", "stage5", "stages12_judge"],
}
STAGE_VARIANTS = [
    "stages12", "stage1", "stage2", "stage3", "stages123", "stages12_change",
    "stages12_consensus", "stages12_issue", "judge_cal", "stages12_judge",
]  # fmt: skip


def systems(models: Path) -> dict[str, Callable[[], v.Verifier]]:
    return {
        "b0": v.B0,
        "b1": partial(v.b1, models),
        "cascade": partial(v.cascade, models),
        "stage5": partial(v.stage5, models),
        **{n: partial(v.stages_verifier, n, models) for n in STAGE_VARIANTS},
    }


def earlier_final(root: Path) -> Path | None:
    for cfg in sorted(root.glob("*/config.yaml")):
        if yaml.safe_load(cfg.read_text("utf-8")).get("m7_final"):
            return cfg.parent
    return None


def run_final(
    cfg: dict[str, Any],
    make: dict[str, Callable[[], v.Verifier]],
    load_pair: PairLoader,
    labels: Path = LABELS,
    root: Path = Path("runs"),
) -> Path:
    sha = git_sha()
    if sha.endswith("-dirty") or sha == "no-commit":
        raise SystemExit("commit everything first: the final run records the commit (Metrics)")
    if (done := earlier_final(root)) is not None:
        raise SystemExit(f"the test split is run once (D-015); it already ran in {done}")
    cfg = {**cfg, "split": "test", "labels": labels.as_posix(), "m7_final": True}
    run_dir = new_run(cfg, cfg["seed"], root)
    names: dict[Path, str] = {}
    for name in ["b0", "b1", *[s for group in GROUPS.values() for s in group]]:
        sub = run_dir / "systems" / name
        run_eval(cfg, make[name](), labels, load_pair, sub, root / "ledger.jsonl")
        write_report(sub, cfg, name)
        names[sub] = name
    texts: list[str] = []
    summary: dict[str, dict[str, Any]] = {}
    for base, others in GROUPS.items():
        at = run_dir / "systems"
        text, got = comparison(names, at / base, [at / s for s in others], cfg, "test")
        texts.append(text)
        summary[base] = got
    (run_dir / "report").mkdir()
    (run_dir / "report" / "comparisons.md").write_text("\n".join(texts), "utf-8")
    decisions = {h: g[h] for g in summary.values() for h in HYPOTHESES if h in g}
    write_summary(run_dir, {**decisions, "comparisons": summary})
    return run_dir


def main(argv: Sequence[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/final.yaml")
    cfg = yaml.safe_load(Path(ap.parse_args(argv).config).read_text("utf-8"))
    loader = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    run_dir = run_final(cfg, systems(Path(cfg["models"])), loader)
    print(run_dir)
    return run_dir


if __name__ == "__main__":
    main()
