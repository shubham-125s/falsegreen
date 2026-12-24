"""Paired comparison of eval runs against a baseline run (M4).

Run: `uv run python -m falsegreen.eval.compare runs/<baseline> runs/<a> [runs/<b> ...]`. Writes
runs/<id>/report/comparison.md. Differences use the same bootstrap draws for both systems.
"""

from __future__ import annotations

import csv
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from falsegreen.eval import bootstrap as bs
from falsegreen.eval import metrics as m
from falsegreen.runs import new_run, write_summary

# (baseline, system): the only comparisons that are primary; all others are exploratory (95%)
HYPOTHESES = {
    ("b0", "stages12"): ("H1", 0.10),
    ("stages12", "stages123"): ("H2", 0.05),
    ("b1", "cascade"): ("H3", -0.05),
}
Metric = Callable[[Sequence[int], Sequence[float]], float]


def hypothesis(baseline: str, system: str) -> tuple[str, float] | None:
    """(name, margin) of the pre-registered hypothesis this comparison is about, if any."""
    return HYPOTHESES.get((baseline, system))


def load_run(run: Path) -> tuple[list[tuple[str, str, int]], list[float], list[float]]:
    """(instance, submitter, label), P(wrong) and dollars of every pair of an eval run."""

    def rows(name: str) -> list[dict[str, str]]:
        with (run / "outputs" / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    p = {
        (r["instance_id"], r["submitter"]): (float(r["p_wrong"]), float(r["dollars"]))
        for r in rows("predictions.csv")
    }
    keys = sorted((r["instance_id"], r["submitter"], int(r["label"])) for r in rows("labels.csv"))
    return keys, [p[k[0], k[1]][0] for k in keys], [p[k[0], k[1]][1] for k in keys]


def cost_share(base: Path, other: Path) -> float:
    """Mean model dollars per verdict of `other`, as a share of `base`'s."""
    return m.per_verdict(load_run(other)[2]) / m.per_verdict(load_run(base)[2])


def compare(
    base: Path, other: Path, cfg: dict[str, Any], primary: bool
) -> tuple[dict[str, bs.Interval], bs.Interval]:
    """other - base per metric, and the PR-AUC of `other` itself. Only a primary comparison
    gets the Bonferroni-adjusted level (pre-registration, Multiplicity)."""
    level = bs.PRIMARY if primary else bs.SECONDARY
    keys, s0, _ = load_run(base)
    keys1, s1, _ = load_run(other)
    if keys != keys1:
        raise ValueError(f"{base} and {other} do not score the same labelled pairs")
    y = [k[2] for k in keys]
    draws = bs.resample_instances([k[0] for k in keys], cfg["resamples"], cfg["seed"])

    def recall(yy: Sequence[int], ss: Sequence[float]) -> float:
        return m.at_false_alarm(yy, ss, cfg["max_false_alarm"]).recall

    table: dict[str, tuple[Metric, float]] = {
        "PR-AUC": (m.average_precision, level),
        "ROC-AUC": (m.roc_auc, bs.SECONDARY),
        f"Recall at {cfg['max_false_alarm']:.0%} false alarms": (recall, bs.SECONDARY),
    }

    def on(f: Metric, s: list[float]) -> bs.Stat:
        return lambda idx: f([y[i] for i in idx], [s[i] for i in idx])

    ap = m.average_precision
    own = bs.interval(on(ap, s1), draws, level, ap(y, s1))
    return {
        name: bs.paired(on(f, s1), on(f, s0), draws, lv, f(y, s1) - f(y, s0))
        for name, (f, lv) in table.items()
    }, own


def comparison(
    names: dict[Path, str], base: Path, others: Sequence[Path], cfg: dict[str, Any], split: str
) -> tuple[str, dict[str, Any]]:
    """Markdown table and summary of `others` against `base`. On "test" (the M7 run) the
    pre-registered rule decides the hypotheses; on "dev" it is only applied for information."""
    lines = [
        f"# Comparison with {names[base]} on {split}",
        "",
        "Differences are system minus baseline, from the same bootstrap draws over instances.",
        "The single M7 run on the test split decides H1; H2 and H3 are not tested (D-060)."
        if split == "test"
        else "Development figures: the hypotheses are decided only on the M7 test run.",
        "",
        "| system | metric | difference | interval | level | undefined resamples |",
        "|---|---|---|---|---|---|",
    ]
    values = ["", "| system | PR-AUC | interval | level |", "|---|---|---|---|"]
    summary: dict[str, Any] = {"baseline": names[base]}
    for r in others:
        about = hypothesis(names[base], names[r])
        got, own = compare(base, r, cfg, about is not None)
        values.append(
            f"| {names[r]} | {own.point:.3f} | [{own.lo:.3f}, {own.hi:.3f}] | {own.level:.2%} |"
        )
        lines += [
            f"| {names[r]} | {metric} | {ci.point:+.3f} | [{ci.lo:+.3f}, {ci.hi:+.3f}] | "
            f"{ci.level:.2%} | {ci.undefined} |"
            for metric, ci in got.items()
        ]
        summary[names[r]] = {
            k: {"difference": v.point, "lo": v.lo, "hi": v.hi, "level": v.level}
            for k, v in got.items()
        }
        if about:
            name, margin = about
            d = got["PR-AUC"]
            if name == "H3":
                summary["cost_share"] = share = cost_share(base, r)
                rule = bs.decide_cheaper(d.lo, d.hi, margin, share)
            else:
                rule = bs.decide(d.point, d.lo, d.hi, margin)
            key = name.lower() if split == "test" else f"{name.lower()}_rule_applied_to_dev"
            summary[key] = rule
    return "\n".join(lines + values) + "\n", summary


def main(argv: Sequence[str]) -> Path:
    base, *others = map(Path, argv)
    # the baseline eval's own settings and labels, so the comparison records what it compared
    cfg = yaml.safe_load((base / "config.yaml").read_text("utf-8"))
    cfg.pop("verifier")
    names = {
        r: yaml.safe_load((r / "config.yaml").read_text("utf-8"))["verifier"]
        for r in (base, *others)
    }
    run_dir = new_run(
        {**cfg, "baseline": base.as_posix(), "compared": [r.as_posix() for r in others]},
        cfg["seed"],
    )
    text, summary = comparison(names, base, others, cfg, "dev")
    (run_dir / "report").mkdir()
    (run_dir / "report" / "comparison.md").write_text(text, "utf-8")
    write_summary(run_dir, summary)
    print(run_dir)
    return run_dir


if __name__ == "__main__":
    main(sys.argv[1:])
