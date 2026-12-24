"""README figures from committed runs (M8): `uv run python -m falsegreen.viz` writes docs/img/*.svg.

Every mark comes from the single M7 run (`runs/20261224T063428Z-40bb20`): PR-AUC and its
interval from each system's report, the ranking from its predictions and labels. The pipeline
figure is a diagram, not data. Animations are CSS only and stop under `prefers-reduced-motion`;
without animation every figure shows its final state. Colours: the dataviz reference palette
(blue = the pre-registered primary system, orange = wrong patch; orange is below 3:1 on white,
so wrong patches are also labelled).
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

RUN = Path("runs/20261224T063428Z-40bb20")
OUT = Path("docs/img")
BLUE, ORANGE, INK, INK2, MUTED, GRID = (
    "#257de0",
    "#f47230",
    "#191919",
    "#666666",
    "#c9c9c9",
    "#ececec",
)
FONT = "font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif"
SYSTEMS = [
    ("b0", "B0: tests pass", False),
    ("stage1", "Stage 1 alone", False),
    ("stages12", "Stages 1-2 (primary)", True),
    ("stage2", "Stage 2 alone", False),
]


def style(extra: str) -> str:
    return (
        f"<style>text{{{FONT};fill:{INK}}} .s{{fill:{INK2};font-size:12px}}"
        f" {extra} @media (prefers-reduced-motion: reduce){{*{{animation:none!important}}}}</style>"
    )


def svg(w: int, h: int, title: str, body: str, css: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}"'
        f' role="img" aria-label="{title}"><title>{title}</title>{style(css)}'
        f'<rect width="{w}" height="{h}" rx="12" fill="#ffffff"/>{body}</svg>\n'
    )


def pr_auc(system: str) -> tuple[float, float, float]:
    text = (RUN / "systems" / system / "report" / "report.md").read_text("utf-8")
    m = re.search(r"^\| PR-AUC \| ([\d.]+) \| \[([\d.]+), ([\d.]+)\]", text, re.M)
    assert m, system
    p, lo, hi = map(float, m.groups())
    return p, lo, hi


def interval_figure() -> str:
    w, left, right, top, row = 800, 190, 760, 64, 46

    def x(v: float) -> float:
        return left + v * (right - left)

    body = [
        '<text x="24" y="30" font-size="17" font-weight="600">PR-AUC on the test split</text>',
        f'<text x="24" y="50" class="s">293 patches, 10 wrong; 98.33% intervals; higher is better'
        f" ({RUN.name})</text>",
    ]
    h = top + row * len(SYSTEMS) + 34
    for v in (0, 0.25, 0.5, 0.75, 1):
        body.append(
            f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{top - 6}" y2="{h - 30}" stroke="{GRID}"/>'
        )
        body.append(
            f'<text x="{x(v):.1f}" y="{h - 12}" class="s" text-anchor="middle">{v:g}</text>'
        )
    for i, (name, label, primary) in enumerate(SYSTEMS):
        p, lo, hi = pr_auc(name)
        y, c = top + i * row + 16, BLUE if primary else "#8a8a8a"
        weight = ' font-weight="600"' if primary else ""
        d = f"{0.3 + 0.35 * i:.2f}s"
        body += [
            f'<text x="24" y="{y + 4}" font-size="14"{weight}>{label}</text>',
            f'<line class="ci" style="animation-delay:{d}" x1="{x(lo):.1f}" x2="{x(hi):.1f}"'
            f' y1="{y}" y2="{y}" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
            f'<circle class="dot" style="animation-delay:{d}" cx="{x(p):.1f}" cy="{y}" r="6"'
            f' fill="{c}" stroke="#ffffff" stroke-width="2"/>',
            f'<text class="dot" style="animation-delay:{d}" x="{x(p):.1f}" y="{y - 11}"'
            f' font-size="12" text-anchor="middle"{weight}>{p:.3f}</text>',
        ]
    css = (
        ".ci{transform-box:fill-box;transform-origin:center;animation:grow .9s ease-out both}"
        " .dot{animation:fade .5s ease-out both}"
        " @keyframes grow{from{transform:scaleX(0)}} @keyframes fade{from{opacity:0}}"
    )
    return svg(w, h, "PR-AUC of four systems on the test split", "".join(body), css)


def ranked(system: str) -> list[int]:
    """Labels in the order of the system's P(wrong), most suspicious first."""
    out = RUN / "systems" / system / "outputs"
    label = {
        (r["instance_id"], r["submitter"]): int(r["label"])
        for r in csv.DictReader((out / "labels.csv").open(encoding="utf-8"))
    }
    rows = sorted(
        csv.DictReader((out / "predictions.csv").open(encoding="utf-8")),
        key=lambda r: (-float(r["p_wrong"]), r["instance_id"], r["submitter"]),
    )
    return [label[(r["instance_id"], r["submitter"])] for r in rows]


def caught_at_10pct(labels: list[int]) -> int:
    """Wrong patches ranked above the point where 10% of correct ones are flagged."""
    allowed, seen = int(0.10 * labels.count(0)), 0
    caught = 0
    for y in labels:
        if y == 0:
            seen += 1
            if seen > allowed:
                break
        caught += y
    return caught


def ranking_figure() -> str:
    w, left, right = 800, 190, 770
    step = (right - left) / 293
    body = [
        '<text x="24" y="30" font-size="17" font-weight="600">'
        "Where the 10 wrong patches land</text>",
        '<text x="24" y="50" class="s">Each tick is one test-passing patch, ranked from most'
        " suspicious (left) to least; orange = wrong</text>",
    ]
    y = 96
    body += [
        f'<text x="24" y="{y - 8}" font-size="14">B0: tests pass</text>',
        f'<rect x="{left}" y="{y - 26}" width="{right - left}" height="30" rx="4" fill="{GRID}"/>',
        f'<text x="{(left + right) / 2:.0f}" y="{y - 7}" class="s" text-anchor="middle">'
        "all 293 tied: every patch passes, so nothing is ranked</text>",
    ]
    for system, label, primary in [s for s in SYSTEMS if s[0] in ("stages12", "stage2")]:
        y += 66
        labels = ranked(system)
        caught = caught_at_10pct(labels)
        weight = ' font-weight="600"' if primary else ""
        body.append(f'<text x="24" y="{y - 8}" font-size="14"{weight}>{label}</text>')
        cut = None
        seen = 0
        for i, wrong in enumerate(labels):
            seen += not wrong
            if cut is None and seen > int(0.10 * labels.count(0)):
                cut = left + i * step
            h, c = (34, ORANGE) if wrong else (16, MUTED)
            d = f"{0.2 + i * 0.006:.3f}s"
            body.append(
                f'<rect class="t{" w" if wrong else ""}" style="animation-delay:{d}"'
                f' x="{left + i * step:.2f}" y="{y - h:.0f}" width="{max(step - 0.6, 0.8):.2f}"'
                f' height="{h}" fill="{c}"/>'
            )
        assert cut is not None
        body += [
            f'<line x1="{cut:.1f}" x2="{cut:.1f}" y1="{y - 44}" y2="{y + 6}" stroke="{INK2}"'
            ' stroke-dasharray="3 3"/>',
            f'<text x="{cut + 6:.1f}" y="{y - 36}" class="s">10% false alarms: {caught} of 10'
            " wrong caught</text>",
        ]
    h = y + 40
    body.append(
        f'<text x="24" y="{h - 14}" class="s">Ranking by P(wrong) from {RUN.name};'
        " ties broken by instance id</text>"
    )
    css = (
        ".t{transform-box:fill-box;transform-origin:bottom;animation:rise .35s ease-out both}"
        " .w{animation:rise .35s ease-out both,pop .6s ease-in-out 2.4s 2}"
        " @keyframes rise{from{transform:scaleY(0)}} @keyframes pop{50%{opacity:.35}}"
    )
    return svg(w, h, "Ranking of the 293 test patches by three systems", "".join(body), css)


def pipeline_figure() -> str:
    w, h = 800, 230

    def box(x: int, y: int, bw: int, title: str, sub: str, c: str = INK) -> str:
        return (
            f'<rect x="{x}" y="{y}" width="{bw}" height="58" rx="10" fill="#ffffff" stroke="{c}"'
            f' stroke-width="1.5"/><text x="{x + bw / 2}" y="{y + 25}" text-anchor="middle"'
            f' font-size="14" font-weight="600">{title}</text><text x="{x + bw / 2}" y="{y + 43}"'
            f' text-anchor="middle" class="s">{sub}</text>'
        )

    def flow(d: str) -> str:
        return (
            f'<path d="{d}" fill="none" stroke="{GRID}" stroke-width="3"/>'
            f'<path class="f" d="{d}" fill="none" stroke="{BLUE}" stroke-width="3"'
            ' stroke-dasharray="6 14" stroke-linecap="round"/>'
        )

    body = [
        flow("M 176 115 C 210 115 210 66 250 66"),
        flow("M 176 115 C 210 115 210 164 250 164"),
        flow("M 450 66 C 490 66 490 115 524 115"),
        flow("M 450 164 C 490 164 490 115 524 115"),
        flow("M 664 115 L 690 115"),
        box(24, 86, 152, "Patch", "repo + issue + diff"),
        box(250, 37, 200, "Stage 1", "static features of the diff"),
        box(250, 135, 200, "Stage 2", "repo's own tests, sandboxed"),
        box(524, 86, 140, "Combiner", "logistic regression"),
        f'<rect x="690" y="86" width="86" height="58" rx="10" fill="{BLUE}"/>'
        '<text x="733" y="111" text-anchor="middle" font-size="14" font-weight="600"'
        ' style="fill:#ffffff">P(wrong)</text><text x="733" y="129" text-anchor="middle"'
        ' font-size="12" style="fill:#ffffff">for review</text>',
        f'<text x="24" y="{h - 14}" class="s">No model call: stage 2 runs every test file on the'
        " base commit twice and with the patch, offline, in Docker</text>",
    ]
    css = ".f{animation:flow 1.6s linear infinite} @keyframes flow{to{stroke-dashoffset:-40}}"
    return svg(w, h, "falsegreen pipeline: stages 1 and 2 feed a combiner", "".join(body), css)


FIGURES = {
    "pipeline.svg": pipeline_figure,
    "pr_auc.svg": interval_figure,
    "ranking.svg": ranking_figure,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, make in FIGURES.items():
        (OUT / name).write_text(make(), "utf-8", newline="\n")
        print(OUT / name)


if __name__ == "__main__":
    main()
