"""Accuracy against cost: every system, and the cascade at every escalation share (M6).

Run: `uv run python -m falsegreen.eval.frontier runs/<b1> runs/<stages12> ...` (eval runs). Writes
runs/<id>/report/frontier.md and two plots. Exploratory: nothing is chosen from it.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import yaml

from falsegreen.eval import bootstrap as bs
from falsegreen.eval import metrics as m
from falsegreen.eval.compare import load_run
from falsegreen.eval.fit_router import cascade_scores
from falsegreen.runs import new_run, write_summary

Point = tuple[float, float]  # dollars per verdict, accuracy


def plot(ylabel: str, systems: dict[str, Point], curve: Sequence[Point]) -> str:
    """Systems as labelled dots, the cascade's curve as a line; y runs from 0 to 1."""
    left, top, w, h = 60, 30, 440, 520
    xmax = max(x for x, _ in [*systems.values(), *curve]) * 1.05 or 1.0

    def at(p: Point) -> Point:
        return left + p[0] / xmax * w, top + (1 - p[1]) * h

    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 610" width="680" height="610" '
        'font-family="sans-serif" font-size="12"><rect width="680" height="610" fill="#fff"/>',
        f'<rect x="{left}" y="{top}" width="{w}" height="{h}" fill="none" stroke="#888"/>',
        f'<text x="{left + w / 2}" y="{top + h + 40}" text-anchor="middle">model dollars per '
        f"verdict</text>",
        f'<text x="18" y="{top + h / 2}" text-anchor="middle" '
        f'transform="rotate(-90 18 {top + h / 2})">{escape(ylabel)}</text>',
    ]
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        x, y = left + t * w / 1.05, top + (1 - t) * h
        out += [
            f'<text x="{x:.1f}" y="{top + h + 16}" text-anchor="middle">{t * xmax / 1.05:.3f}'
            f"</text>",
            f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{t:.2f}</text>',
        ]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in map(at, curve))
    out.append(f'<polyline points="{line}" fill="none" stroke="#1f5fa8" stroke-width="1.5"/>')
    names: dict[Point, list[str]] = {}
    for name, p in systems.items():
        names.setdefault(p, []).append(name)
    dots = sorted((at(p), ", ".join(who)) for p, who in names.items())
    out += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#c2410c"/>' for (x, y), _ in dots]
    boxes = [(x - 5, y - 5, x + 5, y + 5) for (x, y), _ in dots]  # no label may cover these
    for (x, y), text in dots:
        for step in range(40):  # right of the dot, else ever further above or below it
            base = y + 4 + (step + 1) // 2 * 7 * (-1 if step % 2 else 1)
            box = (x + 7, base - 10, x + 9 + 6.5 * len(text), base + 2)
            if base > top + h - 2 and base != y + 4:
                continue  # would run into the axis
            if not any(
                box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in boxes
            ):
                break
        boxes.append(box)
        if base != y + 4:
            out.append(f'<path d="M{x:.1f} {y:.1f}L{x + 7:.1f} {base - 4:.1f}" stroke="#c2410c"/>')
        out.append(f'<text x="{x + 8:.1f}" y="{base:.1f}">{escape(text)}</text>')
    return "\n".join([*out, "</svg>"]) + "\n"


def frontier(runs: dict[str, Path], cfg: dict[str, Any], out: Path) -> dict[str, Any]:
    loaded = {name: load_run(r) for name, r in runs.items()}
    keys = loaded["b1"][0]
    if any(got[0] != keys for got in loaded.values()):
        raise ValueError("the eval runs do not score the same labelled pairs")
    y = [k[2] for k in keys]
    draws = bs.resample_instances([k[0] for k in keys], cfg["resamples"], cfg["seed"])
    far = cfg["max_false_alarm"]

    def recall(yy: Sequence[int], ss: Sequence[float]) -> float:
        return m.at_false_alarm(yy, ss, far).recall

    lines = [
        "# Accuracy against cost on dev", "",
        "Development figures, exploratory. Intervals are 95%, over instances.", "",
        f"| system | recall at {far:.0%} false alarms | PR-AUC | model dollars per verdict |",
        "|---|---|---|---|",
    ]  # fmt: skip
    stats: dict[str, dict[str, float]] = {}
    for name, (_, s, usd) in loaded.items():
        cells = []
        for f in (recall, m.average_precision):

            def stat(idx: list[int], f: Any = f, s: list[float] = s) -> float:
                return float(f([y[i] for i in idx], [s[i] for i in idx]))

            ci = bs.interval(stat, draws, bs.SECONDARY, f(y, s))
            cells.append(f"{ci.point:.3f} [{ci.lo:.3f}, {ci.hi:.3f}]")
        mean = m.per_verdict(usd)
        stats[name] = {"recall": recall(y, s), "pr_auc": m.average_precision(y, s), "usd": mean}
        lines.append(f"| {name} | {' | '.join(cells)} | {mean:.4f} |")

    first, (_, full, usd) = loaded["stages12"][1], loaded["stages12_judge"]
    curve = []
    for t in [float("inf"), *sorted(set(first), reverse=True)]:
        s, spent = cascade_scores(first, full, usd, t)
        share = sum(p >= t for p in first) / len(first)
        curve.append((share, m.per_verdict(spent), recall(y, s), m.average_precision(y, s)))
    lines += [
        "", "## The cascade at other escalation shares", "",
        "| share of pairs sent to the judge | dollars per verdict | recall | PR-AUC |",
        "|---|---|---|---|",
    ]  # fmt: skip
    for q in range(0, 101, 10):  # the largest share that is not above q%
        c = max(c for c in curve if c[0] <= q / 100 + 1e-9)
        lines.append(f"| {c[0]:.1%} | {c[1]:.4f} | {c[2]:.3f} | {c[3]:.3f} |")
    lines += ["", "![Recall](frontier_recall.svg)", "![PR-AUC](frontier_pr_auc.svg)", ""]
    out.mkdir(parents=True)
    (out / "frontier.md").write_text("\n".join(lines), "utf-8", newline="\n")
    for key, col, label in (
        ("recall", 2, f"recall at {far:.0%} false alarms"),
        ("pr_auc", 3, "PR-AUC"),
    ):
        dots = {n: (v["usd"], v[key]) for n, v in stats.items()}
        svg = plot(label, dots, [(c[1], c[col]) for c in curve])
        (out / f"frontier_{key}.svg").write_text(svg, "utf-8", newline="\n")
    return stats


def main(argv: Sequence[str]) -> None:
    cfg = yaml.safe_load(Path("config/eval_dev.yaml").read_text("utf-8"))
    runs = {}
    for r in map(Path, argv):
        runs[yaml.safe_load((r / "config.yaml").read_text("utf-8"))["verifier"]] = r
    run_dir = new_run({**cfg, "systems": {n: r.as_posix() for n, r in runs.items()}}, cfg["seed"])
    write_summary(run_dir, frontier(runs, cfg, run_dir / "report"))
    print(run_dir)


if __name__ == "__main__":
    main(sys.argv[1:])
