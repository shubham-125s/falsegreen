"""Evaluation report from a run folder only (M3).

Usage: `uv run python -m falsegreen.eval.report runs/<id>` (or `make report RUN=runs/<id>`).
Reads runs/<id>/config.yaml, outputs/predictions.csv and outputs/labels.csv; writes
runs/<id>/report/report.md, pr_curve.svg and reliability.svg.

The report holds no run id, time or git SHA (those are in the run folder), so the same
inputs give byte-identical files. Every interval wider than `wide_ci` is flagged as too
wide to conclude; dev figures are development numbers, never support for H1-H3.
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import yaml

from falsegreen.eval import bootstrap as bs
from falsegreen.eval import metrics as m


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _f(x: float | None) -> str:
    return "n/a" if x is None or math.isnan(x) else f"{x:.3f}"


def _flag(ci: bs.Interval, wide: float) -> str:
    if math.isnan(ci.lo):
        return "undefined in every resample"
    notes = []
    if ci.width > wide:
        notes.append(f"too wide to conclude (width {ci.width:.3f} > {wide:.2f})")
    if ci.undefined:
        notes.append(f"undefined in {ci.undefined} resamples")
    return "; ".join(notes)


def _svg(
    title: str,
    xlabel: str,
    ylabel: str,
    curve: Sequence[tuple[float, float]],
    reference: Sequence[tuple[float, float]],
) -> str:
    """A small unit-square line plot: `curve` with markers, `reference` dashed."""
    w, h, left, top, size = 360, 330, 60, 40, 240

    def pt(x: float, y: float) -> str:
        return f"{left + x * size:.1f},{top + (1 - y) * size:.1f}"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" font-family="sans-serif" font-size="12">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{w / 2}" y="22" text-anchor="middle" font-size="14">{escape(title)}</text>',
        f'<rect x="{left}" y="{top}" width="{size}" height="{size}" fill="none" stroke="#888"/>',
    ]
    for t in (0.0, 0.5, 1.0):
        x, y = left + t * size, top + (1 - t) * size
        parts += [
            f'<text x="{x:.1f}" y="{top + size + 16}" text-anchor="middle">{t:.1f}</text>',
            f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{t:.1f}</text>',
        ]
    parts += [
        f'<text x="{left + size / 2}" y="{top + size + 36}" text-anchor="middle">'
        f"{escape(xlabel)}</text>",
        f'<text x="18" y="{top + size / 2}" text-anchor="middle" '
        f'transform="rotate(-90 18 {top + size / 2})">{escape(ylabel)}</text>',
    ]
    if reference:
        pts = " ".join(pt(x, y) for x, y in reference)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="#999" stroke-dasharray="4 3"/>')
    if curve:
        pts = " ".join(pt(x, y) for x, y in curve)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="#1f5fa8" stroke-width="2"/>')
        for x, y in curve:
            cx, cy = pt(x, y).split(",")
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="3.5" fill="#1f5fa8"/>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write_report(run_dir: Path, cfg: dict[str, Any], verifier: str) -> Path:
    labels = _read(run_dir / "outputs" / "labels.csv")
    preds = _read(run_dir / "outputs" / "predictions.csv")

    def key(r: dict[str, str]) -> tuple[str, str]:
        return r["instance_id"], r["submitter"]

    pmap = {key(p): p for p in preds}
    if len(pmap) != len(preds) or sorted(pmap) != sorted(key(r) for r in labels):
        raise ValueError("predictions do not match the labelled pairs one to one")
    rows = sorted(labels, key=key)
    y = [int(r["label"]) for r in rows]
    s = [float(pmap[key(r)]["p_wrong"]) for r in rows]
    verdicts = [pmap[key(r)]["verdict"] for r in rows]
    dollars = [float(pmap[key(r)]["dollars"]) for r in rows]
    seconds = [float(pmap[key(r)]["seconds"]) for r in rows]
    groups = [r["instance_id"] for r in rows]

    far, bins, wide = cfg["max_false_alarm"], cfg["ece_bins"], cfg["wide_ci"]
    draws = bs.resample_instances(groups, cfg["resamples"], cfg["seed"])

    def on(f: Callable[[list[int], list[float]], float | None]) -> bs.Stat:
        def stat(idx: list[int]) -> float:
            v = f([y[i] for i in idx], [s[i] for i in idx])
            return math.nan if v is None else v

        return stat

    def precision(yy: list[int], ss: list[float]) -> float | None:
        return m.at_false_alarm(yy, ss, far).precision

    def recall(yy: list[int], ss: list[float]) -> float:
        return m.at_false_alarm(yy, ss, far).recall

    def ece(yy: list[int], ss: list[float]) -> float:
        return m.ece(yy, ss, bins)

    op = m.at_false_alarm(y, s, far)
    table: list[tuple[str, float | None, float, Callable[..., float | None]]] = [
        ("PR-AUC", m.average_precision(y, s), bs.PRIMARY, m.average_precision),
        ("ROC-AUC", m.roc_auc(y, s), bs.SECONDARY, m.roc_auc),
        (f"Precision at {far:.0%} false alarms", op.precision, bs.SECONDARY, precision),
        (f"Recall at {far:.0%} false alarms", op.recall, bs.SECONDARY, recall),
        (f"ECE ({bins} equal-mass bins)", m.ece(y, s, bins), bs.SECONDARY, ece),
    ]
    metric_lines = []
    for name, point, level, fn in table:
        if point is None:
            metric_lines.append(f"| {name} | n/a (flags nothing) | n/a | {level:.2%} | |")
            continue
        ci = bs.interval(on(fn), draws, level, point)
        metric_lines.append(
            f"| {name} | {_f(point)} | [{_f(ci.lo)}, {_f(ci.hi)}] | {level:.2%} | "
            f"{_flag(ci, wide)} |"
        )

    cost_lines = []
    for name, vals in (("Dollars per verdict", dollars), ("Seconds per verdict", seconds)):

        def mean(idx: list[int], vals: list[float] = vals) -> float:
            return m.per_verdict([vals[i] for i in idx])

        ci = bs.interval(mean, draws, bs.SECONDARY, m.per_verdict(vals))
        cost_lines.append(
            f"| {name} | {_f(ci.point)} | [{_f(ci.lo)}, {_f(ci.hi)}] | {bs.SECONDARY:.2%} |"
        )

    pos = sum(y)
    by_repo: Counter[str] = Counter(r["repo"] for r in rows)
    wrong_by_repo: Counter[str] = Counter(
        r["repo"] for r, label in zip(rows, y, strict=True) if label
    )
    inst_by_repo: Counter[str] = Counter(
        r["repo"] for r in {r["instance_id"]: r for r in rows}.values()
    )
    vcount = Counter(verdicts)
    let_through = sum(1 for label, v in zip(y, verdicts, strict=True) if label and v == "trust")
    lines = [
        f"# Evaluation report: {verifier} on {cfg.get('split', 'dev')}",
        "",
        "The single M7 run on the test split; H1 is decided in its comparisons."
        if cfg.get("split") == "test"
        else "Dev figures are development numbers. H1 to H3 are decided only on the single M7 "
        "run on the test split (docs/PREREGISTRATION.md).",
        "",
        "## Sample",
        "",
        "| instances | pairs | wrong (label 1) | correct (label 0) |",
        "|---|---|---|---|",
        f"| {len(set(groups))} | {len(y)} | {pos} | {len(y) - pos} |",
        "",
        "| repo | instances | pairs | wrong |",
        "|---|---|---|---|",
        *[
            f"| {repo} | {inst_by_repo[repo]} | {by_repo[repo]} | {wrong_by_repo[repo]} |"
            for repo in sorted(by_repo)
        ],
        "",
        "Only labelled pairs are scored; pairs without a label (`gold_broken`, `infra_error`, "
        "`timeout`, `apply_failed`) are counted in the label run, not here.",
        "",
        "## Verdicts",
        "",
        "| trust | review | reject |",
        "|---|---|---|",
        f"| {vcount['trust']} | {vcount['review']} | {vcount['reject']} |",
        "",
        f"Wrong patches let through (verdict trust): {let_through} of {pos}"
        if vcount["trust"] or vcount["reject"]
        else "No verdict thresholds yet: they are set in M6, so every patch is marked `review`.",
        "",
        "## Metrics",
        "",
        f"Bootstrap over instances: {cfg['resamples']} resamples, seed {cfg['seed']}. "
        f"Intervals wider than {wide:.2f} (the smallest pre-registered margin, H1) are flagged.",
        "",
        "| metric | value | interval | level | flag |",
        "|---|---|---|---|---|",
        *metric_lines,
        "",
        "## Cost",
        "",
        "Seconds and dollars count only what the verifier adds to the shared official test run.",
        "",
        "| measure | value | interval | level |",
        "|---|---|---|---|",
        *cost_lines,
        "",
        "## Plots",
        "",
        "![Precision-recall curve](pr_curve.svg)",
        "![Reliability curve](reliability.svg)",
        "",
    ]
    out = run_dir / "report"
    out.mkdir(parents=True, exist_ok=True)
    report = out / "report.md"
    report.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    share = pos / len(y) if y else 0.0
    (out / "pr_curve.svg").write_text(
        _svg(f"Precision-recall: {verifier}", "recall", "precision",
             m.pr_curve(y, s), [(0.0, share), (1.0, share)]),
        encoding="utf-8", newline="\n",
    )  # fmt: skip
    (out / "reliability.svg").write_text(
        _svg(f"Reliability: {verifier}", "mean P(wrong) in bin", "share wrong in bin",
             [(b.mean_score, b.rate) for b in m.reliability(y, s, bins)], [(0, 0), (1, 1)]),
        encoding="utf-8", newline="\n",
    )  # fmt: skip
    return report


def main(argv: Sequence[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path)
    args = ap.parse_args(argv)
    cfg = yaml.safe_load((args.run_dir / "config.yaml").read_text(encoding="utf-8"))
    report = write_report(args.run_dir, cfg, cfg["verifier"])
    print(report)
    return report


if __name__ == "__main__":
    main()
