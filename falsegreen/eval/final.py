"""The single M7 run on the test split (pre-registration, Hypotheses; D-015, D-057).

Usage: `uv run python -m falsegreen.eval.final` (config/final.yaml). It runs once: it refuses a tree
with uncommitted changes, and any earlier final run. Every system is scored from the committed
test stage runs that config/verifier_test.yaml names (replays at max_usd 0, so no model call is
paid here), then compared with B0; the rule decides H1. H2 and H3 are not tested (D-060): stage 3
and the judges were dropped for cost before any test label was seen.

Calibration (D-057, Platt): every combiner is an L2 logistic regression fitted on dev. That is
Platt scaling, so no further step comes after it.

Writes runs/<id>/systems/<system>/ (one eval run each, with its report) and
runs/<id>/report/comparisons.md; summary.json holds the decision.
"""

from __future__ import annotations

import argparse
import subprocess
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Any

import yaml

from falsegreen.eval import verifiers as v
from falsegreen.eval.compare import comparison
from falsegreen.eval.report import write_report
from falsegreen.eval.run import (
    PairLoader,
    dev_pair_loader,
    labelled_rows,
    pair_rows,
    predict_all,
    write_eval,
)
from falsegreen.runs import git_sha, new_run, write_summary

HYPOTHESES = ("h1", "h2", "h3")
LABELS = Path("data/labels/held_out.csv")  # written by falsegreen.data.held_out_labels only
PAIRS = Path("data/labels/held_out_pairs.csv")  # the same pairs, without labels (D-058)

STAGE_VARIANTS = ["stages12", "stage1", "stage2"]  # all compared with b0; stages12 decides H1


def systems(models: Path) -> dict[str, Callable[[], v.Verifier]]:
    return {"b0": v.B0, **{n: partial(v.stages_verifier, n, models) for n in STAGE_VARIANTS}}


def earlier_final(root: Path) -> Path | None:
    # shortcut: sees this machine's runs/ only; the final run happens here, after a full sync
    for cfg in sorted(root.glob("*/config.yaml")):
        if (yaml.safe_load(cfg.read_text("utf-8")) or {}).get("m7_final"):
            return cfg.parent
    return None


def container_misses(verifier: object) -> int:
    """Container runs a verifier executed instead of replaying them from the cache."""
    sandbox = getattr(getattr(verifier, "context", None), "sandbox", None)
    return int(getattr(sandbox, "misses", 0))


def evidence(models: Path) -> list[str]:
    """Every run the scores come from: models, evidence and what it replays."""
    cfg = yaml.safe_load(models.read_text("utf-8"))
    replayed = [r for runs in cfg.get("replayed_runs", {}).values() for r in runs]
    return sorted({cfg["combiner_run"], *cfg["evidence_runs"].values(), *replayed})


def uncommitted(paths: Sequence[str]) -> list[str]:
    """Paths that git does not track, or that differ from the commit (hard rule 2)."""

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

    return [
        p for p in paths if not git("ls-files", "--", p) or git("status", "--porcelain", "--", p)
    ]


def run_final(
    cfg: dict[str, Any],
    make: dict[str, Callable[[], v.Verifier]],
    load_pair: PairLoader,
    runs: Sequence[str],
    labels: Path = LABELS,
    pairs: Path = PAIRS,
    root: Path = Path("runs"),
) -> Path:
    """`runs`: the committed runs the scores come from (`evidence`)."""
    sha = git_sha()
    if sha.endswith("-dirty") or sha == "no-commit":
        raise SystemExit("commit everything first: the final run records the commit (Metrics)")
    if (done := earlier_final(root)) is not None:
        raise SystemExit(f"the test split is run once (D-015); it already ran in {done}")
    if missing := uncommitted(runs):
        raise SystemExit(f"commit the runs the scores come from first: {missing}")
    # Every score before the run exists: a failure here leaves no final run and reads no label.
    rows = pair_rows(pairs)
    order = ["b0", *STAGE_VARIANTS]
    built = {n: make[n]() for n in order}
    scored = {n: predict_all(built[n], rows, load_pair, root / "ledger.jsonl") for n in order}
    # a container run missing from the cache was run again here, not taken from the evidence runs
    if missed := {n: k for n, b in built.items() if (k := container_misses(b))}:
        raise SystemExit(f"container runs not in the cache (copy runs/cache first): {missed}")
    truth = labelled_rows(labels)
    if [(r.instance_id, r.submitter) for r in truth] != [
        (r.instance_id, r.submitter) for r in rows
    ]:
        raise SystemExit(f"{labels} and {pairs} do not list the same labelled pairs")
    cfg = {**cfg, "split": "test", "labels": labels.as_posix(), "m7_final": True}
    run_dir = new_run(cfg, cfg["seed"], root)
    names: dict[Path, str] = {}
    for name in order:
        sub = run_dir / "systems" / name
        write_eval(sub, name, scored[name], truth)
        write_report(sub, cfg, name)
        names[sub] = name
    base, *others = names
    text, compared = comparison(names, base, others, cfg, "test")
    (run_dir / "report").mkdir()
    (run_dir / "report" / "comparisons.md").write_text(text, "utf-8")
    decisions = {h: compared.get(h, "not tested") for h in HYPOTHESES}
    sample = {
        "instances": len({r.instance_id for r in truth}),
        "pairs": len(truth),
        "wrong": sum(r.label for r in truth),
    }  # reported with every decision, inconclusive ones above all (Hypotheses)
    write_summary(run_dir, {**decisions, **sample, "comparisons": compared})
    return run_dir


def main(argv: Sequence[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/final.yaml")
    cfg = yaml.safe_load(Path(ap.parse_args(argv).config).read_text("utf-8"))
    loader = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    models = Path(cfg["models"])
    run_dir = run_final(cfg, systems(models), loader, evidence(models))
    print(run_dir)
    return run_dir


if __name__ == "__main__":
    main()
