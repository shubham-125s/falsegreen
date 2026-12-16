"""Paired comparison of eval runs against a baseline run (M4).

Run: `uv run python -m assay.eval.compare runs/<baseline> runs/<a> [runs/<b> ...]`. Writes
runs/<id>/report/comparison.md. Differences use the same bootstrap draws for both systems.
"""

from __future__ import annotations

import csv
import math
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from assay.eval import bootstrap as bs
from assay.eval import metrics as m
from assay.runs import new_run, write_summary

H1_MARGIN = 0.10
Metric = Callable[[Sequence[int], Sequence[float]], float]


def h1_rule(d: float, lo: float, hi: float) -> str:
    """The pre-registered decision rule of H1. It decides H1 only on the M7 test run."""
    if d >= H1_MARGIN and lo > 0:
        return "supported"
    return "refuted" if hi < H1_MARGIN else "inconclusive"


def _load(run: Path) -> tuple[list[tuple[str, str, int]], list[float]]:
    def rows(name: str) -> list[dict[str, str]]:
        with (run / "outputs" / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    p = {(r["instance_id"], r["submitter"]): float(r["p_wrong"]) for r in rows("predictions.csv")}
    keys = sorted((r["instance_id"], r["submitter"], int(r["label"])) for r in rows("labels.csv"))
    return keys, [p[k[0], k[1]] for k in keys]


def compare(base: Path, other: Path, cfg: dict[str, Any]) -> dict[str, bs.Interval]:
    """other - base, per metric."""
    keys, s0 = _load(base)
    keys1, s1 = _load(other)
    if keys != keys1:
        raise ValueError(f"{base} and {other} do not score the same labelled pairs")
    y = [k[2] for k in keys]
    draws = bs.resample_instances([k[0] for k in keys], cfg["resamples"], cfg["seed"])

    def recall(yy: Sequence[int], ss: Sequence[float]) -> float:
        return m.at_false_alarm(yy, ss, cfg["max_false_alarm"]).recall

    table: dict[str, tuple[Metric, float]] = {
        "PR-AUC": (m.average_precision, bs.PRIMARY),
        "ROC-AUC": (m.roc_auc, bs.SECONDARY),
        f"Recall at {cfg['max_false_alarm']:.0%} false alarms": (recall, bs.SECONDARY),
    }

    def on(f: Metric, s: list[float]) -> bs.Stat:
        return lambda idx: f([y[i] for i in idx], [s[i] for i in idx])

    return {
        name: bs.paired(on(f, s1), on(f, s0), draws, level, f(y, s1) - f(y, s0))
        for name, (f, level) in table.items()
    }


def main(argv: Sequence[str]) -> Path:
    base, *others = map(Path, argv)
    cfg = yaml.safe_load(Path("config/eval_dev.yaml").read_text("utf-8"))
    names = {
        r: yaml.safe_load((r / "config.yaml").read_text("utf-8"))["verifier"]
        for r in (base, *others)
    }
    run_dir = new_run(
        {**cfg, "baseline": base.as_posix(), "compared": [r.as_posix() for r in others]},
        cfg["seed"],
    )
    lines = [
        f"# Comparison with {names[base]} on dev",
        "",
        "Differences are system minus baseline, from the same bootstrap draws over instances.",
        "Development figures: H1 is decided only on the M7 test run.",
        "",
        "| system | metric | difference | interval | level | undefined resamples |",
        "|---|---|---|---|---|---|",
    ]
    summary: dict[str, Any] = {"baseline": names[base]}
    for r in others:
        got = compare(base, r, cfg)
        lines += [
            f"| {names[r]} | {metric} | {ci.point:+.3f} | [{ci.lo:+.3f}, {ci.hi:+.3f}] | "
            f"{ci.level:.2%} | {ci.undefined} |"
            for metric, ci in got.items()
        ]
        d = got["PR-AUC"]
        rule = "undefined" if math.isnan(d.lo) else h1_rule(d.point, d.lo, d.hi)
        summary[names[r]] = {
            k: {"difference": v.point, "lo": v.lo, "hi": v.hi} for k, v in got.items()
        } | {"h1_rule_applied_to_dev": rule}
    (run_dir / "report").mkdir()
    (run_dir / "report" / "comparison.md").write_text("\n".join(lines) + "\n", "utf-8")
    write_summary(run_dir, summary)
    print(run_dir)
    return run_dir


if __name__ == "__main__":
    main(sys.argv[1:])
