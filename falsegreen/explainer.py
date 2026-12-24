"""Data and hero image for "The Green That Lies" (M8 explainer).

Run: `uv run python -m falsegreen.explainer`. Reads only committed runs and writes
video/public/falsegreen.json, the single data file that both docs/img/hero.svg (written here)
and the Remotion video in video/ read. Nothing in the video or the SVG is typed by hand: every
count, rank and test name comes from this file.

Sources: the single M7 run `runs/20261224T063428Z-40bb20` (labels and P(wrong) of stages 1-2,
the pre-registered primary system, and of B0) and its stage 1-2 evidence run
`runs/20261221T180139Z-e015b9` (the tests the focus patch breaks). Stage 2 alone is
exploratory and is not used.
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any

RUN = Path("runs/20261224T063428Z-40bb20")
EVIDENCE = Path("runs/20261221T180139Z-e015b9/outputs/stages.jsonl")
DATA = Path("video/public/falsegreen.json")
HERO = Path("docs/img/hero.svg")
FOCUS = ("sympy__sympy-12489", "20250430_zencoder_ai")  # the patch `falsegreen.demo` shows
FALSE_ALARMS = 0.10  # the pre-registered operating point (recall at 10% false alarms)


def _csv(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(path.open(encoding="utf-8")))


def _reported_recall(system: str) -> float:
    text = (RUN / "systems" / system / "report" / "report.md").read_text("utf-8")
    m = re.search(r"^\| Recall at 10% false alarms \| ([\d.]+) \|", text, re.M)
    assert m, f"no recall in the {system} report"
    return float(m.group(1))


def build() -> dict[str, Any]:
    out = RUN / "systems"
    labels = _csv(out / "stages12" / "outputs" / "labels.csv")  # the calm order: as the run lists
    key = [(r["instance_id"], r["submitter"]) for r in labels]
    p = {
        (r["instance_id"], r["submitter"]): float(r["p_wrong"])
        for r in _csv(out / "stages12" / "outputs" / "predictions.csv")
    }
    b0 = {float(r["p_wrong"]) for r in _csv(out / "b0" / "outputs" / "predictions.csv")}
    order = sorted(key, key=lambda k: (-p[k], k))  # most suspicious first; ties by id
    rank = {k: i + 1 for i, k in enumerate(order)}
    wrong = {k for k, r in zip(key, labels, strict=True) if r["label"] == "1"}
    correct = len(key) - len(wrong)
    allowed = int(FALSE_ALARMS * correct)
    seen, flagged = 0, len(order)
    for i, k in enumerate(order):
        seen += k not in wrong
        if seen > allowed:
            flagged = i  # patches ranked above the line
            break
    caught = sum(k in wrong for k in order[:flagged])
    assert caught / len(wrong) == _reported_recall("stages12"), "recall differs from the report"
    ev = next(
        d
        for d in map(json.loads, EVIDENCE.open(encoding="utf-8"))
        if (d["instance_id"], d["submitter"]) == FOCUS
    )
    tests = [
        e.removeprefix("newly failing: ")
        for e in ev["stages"]["suite"]["evidence"]
        if e.startswith("newly failing: ")
    ]
    return {
        "source": {
            "run": RUN.as_posix(),
            "evidence": EVIDENCE.parent.parent.as_posix(),
            "system": "stages12",
        },
        "patches": len(key),
        "instances": len({k[0] for k in key}),
        "wrong": len(wrong),
        "b0_distinct_scores": len(b0),
        "b0_score": min(b0),
        "false_alarm_rate": FALSE_ALARMS,
        "flagged": flagged,
        "false_alarms": flagged - caught,
        "caught": caught,
        "missed": len(wrong) - caught,
        "squares": [{"rank": rank[k], "wrong": k in wrong} for k in key],
        "focus": {
            "instance": FOCUS[0],
            "submitter": FOCUS[1],
            "rank": rank[FOCUS],
            "p_wrong": round(p[FOCUS], 3),
            "wrong": FOCUS in wrong,
            # the evidence keeps the first names only; the count is in the feature log1p(n)
            "tests_broken": round(
                math.expm1(ev["stages"]["suite"]["features"]["log_new_failures"])
            ),
            "tests_listed": len(tests),
            "files": int(ev["stages"]["suite"]["features"]["files_with_new_failures"]),
            "tests": tests,
        },
    }


# --- hero.svg: hand-written CSS animation, 1200x630, 20 s loop -----------------------------
BG, INK, DIM, GREEN, RED = "#0d1110", "#e8ece9", "#7d8a83", "#28b86d", "#c63737"
COLS, CELL, GAP = 21, 22, 6
GRID_X, GRID_Y = 64, 150


def _cell(i: int) -> tuple[int, int]:
    return GRID_X + (i % COLS) * (CELL + GAP), GRID_Y + (i // COLS) * (CELL + GAP)


# timeline in % of 20 s; each caption shows in its window and fades at its edges
SCENES = [
    ("calm", 0, 14),
    ("doubt", 14, 26),
    ("blind", 26, 38),
    ("scan", 38, 52),
    ("reveal", 52, 78),
    ("proof", 78, 88),
    ("end", 88, 100),
]


def _keyframes(name: str, stops: str) -> str:
    return f".{name}{{animation:{name} 20s linear infinite}}@keyframes {name}{{{stops}}}"


def hero(d: dict[str, Any]) -> str:
    f = d["focus"]
    n = d["patches"]
    rate = f"{d['false_alarm_rate']:.0%}"
    captions = {
        "calm": [f"{n} AI patches.", "All pass their tests."],
        "doubt": [f"{d['wrong']} of them are wrong.", "Which ones? The tests can't say."],
        "blind": ["'Tests pass' scores them all the same."],
        "scan": [
            "falsegreen looks again.",
            "Stage 1 reads the diff. Stage 2 runs the repo's tests.",
        ],
        "reveal": [
            f"Sorted by P(wrong): {d['caught']} of {d['wrong']} caught",
            f"at {rate} false alarms (stages 1-2, pre-registered)",
        ],
        "proof": [
            f"It breaks {f['tests_broken']} tests that passed before",
            f"in {f['files']} test files.",
        ],
        "end": [
            f"{d['caught']} caught. {d['missed']} missed.",
            f"{d['wrong']} wrong patches is a small sample.",
        ],
    }
    # Each class's default style is the final sorted frame, shown as is under reduced motion.
    css = [
        "text{font-family:ui-monospace,'SFMono-Regular',Consolas,'Liberation Mono',monospace;"
        f"fill:{INK}}}.dim{{fill:{DIM}}}",
        # squares sit at their sorted place; --x/--y move them back to the calm order
        ".sq{animation:sort 20s cubic-bezier(.6,0,.2,1) infinite}"
        "@keyframes sort{0%,54%{transform:translate(var(--x),var(--y))}62%,95.9%{transform:none}"
        "96%,100%{transform:translate(var(--x),var(--y))}}",
        _keyframes("x", "0%,63%{opacity:0}66%,95.9%{opacity:1}96%,100%{opacity:0}"),
        _keyframes("cut", "0%,66%{opacity:0}69%,93%{opacity:1}95%,100%{opacity:0}"),
        ".lo{opacity:.3}"
        + _keyframes("lo", "0%,68%{opacity:1}71%,95.9%{opacity:.3}96%,100%{opacity:1}"),
        ".scan{opacity:0}"
        + _keyframes(
            "scan",
            "0%,38%{opacity:0;transform:translateX(0)}39%{opacity:1}"
            "51%{opacity:1;transform:translateX(600px)}52%,100%{opacity:0;transform:translateX(600px)}",
        ),
        ".flick{opacity:0;animation:flick 20s steps(1) infinite}"
        "@keyframes flick{0%,15%{opacity:0}16%{opacity:1}17%{opacity:.2}18%{opacity:1}"
        "19%{opacity:.2}20%,25%{opacity:1}26%,100%{opacity:0}}",
        _keyframes("grid", "0%,93%{opacity:1}95%,97%{opacity:0}100%{opacity:1}"),
        _keyframes("fx", "0%,78%{opacity:0}80%,93%{opacity:1}95%,100%{opacity:0}"),
    ]
    for name, a, b in SCENES:
        css.append(f".c-{name}{{opacity:{1 if name == 'end' else 0}}}")
        css.append(
            _keyframes(
                f"c-{name}",
                f"0%,{max(a - 0.01, 0)}%{{opacity:0}}{a + 1.5}%,{b - 1.5}%{{opacity:1}}"
                f"{b}%,100%{{opacity:0}}",
            )
        )
    css.append("@media (prefers-reduced-motion:reduce){*{animation:none!important}}")

    gw = COLS * (CELL + GAP)
    px = GRID_X + gw + 40  # the side panel
    body = [
        f'<rect width="1200" height="630" fill="{BG}"/>',
        '<text x="64" y="74" font-size="30" font-weight="700">The Green That Lies</text>',
        f'<text x="64" y="104" font-size="15" class="dim">{n} real test-split patches '
        f"from {d['instances']} issues ({d['source']['run']})</text>",
    ]
    body.append('<g class="grid">')  # fades out while the loop resets
    for i, sq in enumerate(d["squares"]):
        sx, sy = _cell(sq["rank"] - 1)
        cx, cy = _cell(i)
        lo = ' class="lo"' if sq["rank"] > d["flagged"] and not sq["wrong"] else ""
        body.append(
            f'<g class="sq" style="--x:{cx - sx}px;--y:{cy - sy}px">'
            f'<rect{lo} x="{sx}" y="{sy}" width="{CELL}" height="{CELL}" rx="3" fill="{GREEN}"/>'
        )
        if sq["wrong"]:  # red, and an X for colour-blind readers; shown only after sorting
            body.append(
                f'<g class="x"><rect x="{sx}" y="{sy}" width="{CELL}" height="{CELL}" rx="3"'
                f' fill="{RED}"/><path d="M{sx + 6} {sy + 6}L{sx + CELL - 6} {sy + CELL - 6}'
                f'M{sx + CELL - 6} {sy + 6}L{sx + 6} {sy + CELL - 6}" stroke="{BG}"'
                ' stroke-width="3" stroke-linecap="round"/></g>'
            )
        body.append("</g>")
    body.append("</g>")
    # the false-alarm line, after the last flagged patch in sorted order; its key is in the panel
    lx, ly = _cell(d["flagged"])
    rows = (n + COLS - 1) // COLS
    body.append(
        f'<g class="cut"><line x1="{lx - GAP / 2}" x2="{lx - GAP / 2}" y1="{ly - 4}"'
        f' y2="{ly + CELL + 4}" stroke="{INK}" stroke-width="2"/>'
        f'<text x="{px}" y="{GRID_Y + 300}" font-size="15"><tspan fill="{RED}">\u2715</tspan>'
        " wrong patch (after sorting)</text>"
        f'<text x="{px}" y="{GRID_Y + 324}" font-size="15">| {rate} false-alarm line</text>'
        f'<text x="{px}" y="{GRID_Y + 352}" font-size="15">ranks 1-{d["flagged"]} flagged:'
        f" {d['caught']} wrong, {d['false_alarms']} correct</text></g>"
    )
    body.append(
        f'<rect class="scan" x="{GRID_X - 8}" y="{GRID_Y - 10}" width="3"'
        f' height="{rows * (CELL + GAP) + 14}" fill="{INK}"/>'
    )
    body.append(
        f'<rect class="flick" x="{px}" y="{GRID_Y}" width="{CELL * 2}" height="{CELL * 2}"'
        f' rx="4" fill="none" stroke="{INK}" stroke-width="2"/>'
    )
    # proof: the focus patch is rank 1, top left; the panel lists the first tests it breaks
    fx, fy = _cell(f["rank"] - 1)
    tests = "".join(
        f'<text x="{px}" y="{GRID_Y + 112 + 22 * j}" font-size="14" class="dim">'
        f"\u2715 {t.split('::')[-1]}</text>"
        for j, t in enumerate(f["tests"][:4])
    )
    body.append(
        f'<g class="fx"><rect x="{fx - 4}" y="{fy - 4}" width="{CELL + 8}" height="{CELL + 8}"'
        f' rx="5" fill="none" stroke="{INK}" stroke-width="2"/>'
        f'<text x="{px}" y="{GRID_Y + 16}" font-size="17">rank {f["rank"]} of {n},'
        f" P(wrong) {f['p_wrong']:.3f}</text>"
        f'<text x="{px}" y="{GRID_Y + 42}" font-size="15" class="dim">{f["instance"]}</text>'
        f'<text x="{px}" y="{GRID_Y + 84}" font-size="15">breaks {f["tests_broken"]} existing'
        f" tests, e.g.</text>{tests}</g>"
    )
    for name, lines in captions.items():
        texts = "".join(
            f'<text x="64" y="{570 + 30 * j}" font-size="{24 if j == 0 else 18}"'
            f"{'' if j == 0 else ' class="dim"'}>{t}</text>"
            for j, t in enumerate(lines)
        )
        body.append(f'<g class="c-{name}">{texts}</g>')
    body.append(
        f'<text x="1136" y="600" font-size="30" font-weight="700" text-anchor="end"'
        f' style="fill:{GREEN}">falsegreen</text>'
    )
    title = (
        f"The Green That Lies: {n} AI patches that pass their tests, {d['wrong']} of them wrong."
        f" Sorted by falsegreen's P(wrong) (stages 1-2), {d['caught']} of the {d['wrong']}"
        f" are caught at {rate} false alarms and {d['missed']} are missed."
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200"'
        f' height="630" role="img" aria-label="{title}"><title>{title}</title>'
        f"<style>{''.join(css)}</style>" + "".join(body) + "</svg>\n"
    )


def main() -> None:
    d = build()
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(d, indent=1) + "\n", "utf-8", newline="\n")
    HERO.write_text(hero(json.loads(DATA.read_text("utf-8"))), "utf-8", newline="\n")
    print(DATA, HERO)


if __name__ == "__main__":
    main()
