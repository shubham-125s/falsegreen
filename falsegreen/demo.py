"""Two-minute demo: one real patch that passes its tests and is wrong (M8).

Run: `uv run python -m falsegreen.demo [instance_id submitter]`. Reads committed files only (the M7
run and its stage 1-2 evidence run), so it works in a fresh clone without Docker or a model.
Default: the test patch stages 1-2 rank as most suspicious. If `data/raw/experiments` holds the
patch (it is fetched on first use by a stage run), its first lines are shown too.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

FINAL = Path("runs/20261224T063428Z-40bb20/systems")
EVIDENCE = Path("runs/20261221T180139Z-e015b9/outputs/stages.jsonl")
DEFAULT = ("sympy__sympy-12489", "20250430_zencoder_ai")


def row(path: Path, key: tuple[str, str]) -> dict[str, str]:
    for r in csv.DictReader(path.open(encoding="utf-8")):
        if (r["instance_id"], r["submitter"]) == key:
            return r
    raise SystemExit(f"{key} is not a labelled test pair")


def rank(system: str, key: tuple[str, str]) -> str:
    rows = list(
        csv.DictReader((FINAL / system / "outputs" / "predictions.csv").open(encoding="utf-8"))
    )
    rows.sort(key=lambda r: -float(r["p_wrong"]))
    if len({r["p_wrong"] for r in rows}) == 1:
        return "same score for every patch: no ranking"
    keys = [(r["instance_id"], r["submitter"]) for r in rows]
    return f"rank {keys.index(key) + 1} of {len(keys)}"


def main(instance: str = DEFAULT[0], submitter: str = DEFAULT[1]) -> None:
    key = (instance, submitter)
    label = row(FINAL / "stages12" / "outputs" / "labels.csv", key)["label"]
    stages = next(
        d["stages"]
        for d in map(json.loads, EVIDENCE.open(encoding="utf-8"))
        if (d["instance_id"], d["submitter"]) == key
    )
    print(f"Patch: {submitter} on {instance}  (test split, M7 run)")
    print(
        f"Ground truth: {'WRONG' if label == '1' else 'correct'} (it passes the official tests)\n"
    )
    for system, what in (("b0", "B0, 'tests pass'"), ("stages12", "falsegreen stages 1-2")):
        r = row(FINAL / system / "outputs" / "predictions.csv", key)
        print(f"{what:<23} P(wrong) = {float(r['p_wrong']):.3f}   {rank(system, key)}")
    suite = stages["suite"]
    print("\nStage 2 evidence (repo's own tests, base vs patch, twice each):")
    feats = suite["features"]
    # the evidence lists only the first names; the count is in the feature log1p(n)
    print(
        f"  tests that newly fail: {round(math.expm1(feats['log_new_failures']))}"
        f" in {feats['files_with_new_failures']:.0f} test files"
    )
    for line in suite["evidence"][:5]:
        print(f"  {line}")
    if len(suite["evidence"]) > 5:
        print(f"  ... {len(suite['evidence']) - 5} more listed in the evidence")
    static = stages["static"]["features"]
    print("\nStage 1 (diff only):", ", ".join(f"{k} {v:g}" for k, v in static.items() if v))
    patch = Path("data/raw/experiments") / submitter / "logs" / instance / "patch.diff"
    if patch.exists():
        print(f"\nPatch ({patch}):")
        print("\n".join(patch.read_text("utf-8", errors="replace").splitlines()[:15]))


if __name__ == "__main__":
    main(*sys.argv[1:3])
