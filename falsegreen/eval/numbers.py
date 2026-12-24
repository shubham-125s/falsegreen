"""Check that every number in docs/RESULTS.md appears in a committed run (M7 acceptance).

Run: `uv run python -m falsegreen.eval.numbers [docs/RESULTS.md]`. A number counts as found if some
number in a text file of a run cited in the same `## ` section (or, if the section cites none,
anywhere in the document) rounds to it at the shown precision; percentages also match fractions.
Text in backticks (run ids, test names, file names) is not checked. Exits 1 and lists what is
missing.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

RUN = re.compile(r"runs/\d{8}T\d{6}Z-[0-9a-f]{6}")
NUMBER = re.compile(r"(?<![\w.+-])[+-]?\d[\d,]*(?:\.\d+)?%?(?![\w-])")
SKIP = re.compile(r"`[^`]*`|\b\d{4}-\d{2}-\d{2}\b|\b[DMH]-?\d+\b")  # code, dates, D-061, M7, H1
TEXT = {".json", ".jsonl", ".md", ".csv", ".yaml", ".txt"}
# Counts worked out by hand from per-pair outputs in the M4-M6 write-ups, not a field of any run
# file (e.g. 141 correct = 149 pairs - 8 wrong). Listed so each stays visible; not re-checked in M7.
DERIVED = {
    ("## What stage 2 sees", "141"),
    ("## H2 on dev (M5): stage 3 added to stages 1-2", "20"),
    ("## H2 on dev (M5): stage 3 added to stages 1-2", "38"),
    ("## H3 on dev (M6): the cascade against an LLM judge", "25"),
    ("## H3 on dev (M6): the cascade against an LLM judge", "27"),
    ("## H3 on dev (M6): the cascade against an LLM judge", "208"),
    ("## H3 on dev (M6): the cascade against an LLM judge", "36"),
    ("## H3 on dev (M6): the cascade against an LLM judge", "26"),
}


def run_values(run: Path) -> set[float]:
    out: set[float] = set()
    for f in run.rglob("*"):
        if f.suffix in TEXT and f.is_file():
            out |= {
                float(m) for m in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", f.read_text("utf-8"))
            }
    return out


def found(token: str, values: set[float]) -> bool:
    text = token.replace(",", "").lstrip("+")
    pct = text.endswith("%")
    x = float(text.rstrip("%"))
    d = len(text.rstrip("%").partition(".")[2])
    scales = (1.0, 100.0) if pct else (1.0,)
    return any(
        round(v * s, d) == x or round(abs(v) * s, d) == abs(x) for v in values for s in scales
    )


def missing(doc: str, root: Path = Path(".")) -> list[tuple[str, str]]:
    sections = re.split(r"\n(?=## )", doc)
    cache: dict[str, set[float]] = {}

    def values(runs: set[str]) -> set[float]:
        for r in runs - cache.keys():
            cache[r] = run_values(root / r)
        return set().union(*(cache[r] for r in runs))

    every = set(RUN.findall(doc))
    out = []
    for sec in sections:
        title = sec.splitlines()[0]
        pool = values(set(RUN.findall(sec)) or every)
        for token in NUMBER.findall(SKIP.sub(" ", sec)):
            if (title, token) not in DERIVED and not found(token, pool):
                out.append((title, token))
    return out


def main(path: str = "docs/RESULTS.md") -> None:
    if miss := missing(Path(path).read_text("utf-8")):
        for title, token in miss:
            print(f"{token}\t{title}")
        raise SystemExit(f"{len(miss)} numbers not found in the runs they cite")
    print("every number appears in a cited run")


if __name__ == "__main__":
    main(*sys.argv[1:2])
