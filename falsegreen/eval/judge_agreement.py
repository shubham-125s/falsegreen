"""How much do two judge models disagree on the same pairs? (M6, exploratory)

Run: `uv run python -m falsegreen.eval.judge_agreement runs/<a> runs/<b>` (runs of judge_run). Pairs
that only one run covers are ignored. Labels are not read.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

from falsegreen.eval import metrics as m
from falsegreen.runs import new_run, write_summary

Key = tuple[str, str]


def load_scores(run: Path) -> dict[Key, float]:
    out = {}
    for line in (run / "outputs" / "stages.jsonl").read_text("utf-8").splitlines():
        r = json.loads(line)
        if r["stages"] is None:
            raise ValueError(f"{run}: no reply for {r['instance_id']} by {r['submitter']}")
        out[r["instance_id"], r["submitter"]] = float(r["stages"]["judge"]["score"])
    return out


def _ranks(v: Sequence[float]) -> list[float]:
    """1-based ranks; ties share their mean rank."""
    return [sum(x < a for x in v) + (sum(x == a for x in v) + 1) / 2 for a in v]


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    ra, rb = _ranks(a), _ranks(b)
    mean = (len(a) + 1) / 2
    cov = sum((x - mean) * (y - mean) for x, y in zip(ra, rb, strict=True))
    va, vb = (sum((x - mean) ** 2 for x in r) for r in (ra, rb))
    return float(cov / (va * vb) ** 0.5) if va and vb else m.NAN


def agreement(a: dict[Key, float], b: dict[Key, float]) -> dict[str, object]:
    keys = sorted(a.keys() & b.keys())
    if not keys:
        raise ValueError("the runs share no pair")
    x, y = [a[k] for k in keys], [b[k] for k in keys]
    split = [k for k in keys if (a[k] >= 0.5) != (b[k] >= 0.5)]
    return {
        "pairs": len(keys),
        "different_sides_of_one_half": len(split),
        "mean_absolute_difference": sum(abs(p - q) for p, q in zip(x, y, strict=True)) / len(keys),
        "spearman": spearman(x, y),
        "flagged": [sum(p >= 0.5 for p in s) for s in (x, y)],
        "disagreements": [[*k, a[k], b[k]] for k in split],
    }


def main(argv: Sequence[str]) -> None:
    a, b = map(Path, argv)
    run_dir = new_run({"a": a.as_posix(), "b": b.as_posix()}, 0)
    summary = agreement(load_scores(a), load_scores(b))
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
