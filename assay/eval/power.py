"""How likely is a clear answer? A simulation of the pre-registered decision rules.

Run: `uv run python -m assay.eval.power [config]`. Draws made-up test sets of a given size and
applies the rules for H1 and H2 to them (point estimate, 98.33% bootstrap interval over
instances). It uses only how often and how clustered wrong patches are on dev; the accuracy of
the two compared systems is an assumption, stated per scenario. No test data is read.

Labels are beta-binomial per issue. A score is normal noise, plus a shift for wrong patches that
gives the assumed ROC-AUC; part of the noise is common to an issue's patches (`same_issue`), and
part is common to the two systems (`shared`).
"""

from __future__ import annotations

import csv
import math
import os
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from statistics import NormalDist, fmean, median
from typing import Any

import yaml

from assay.eval.bootstrap import PRIMARY, percentile
from assay.eval.run import labelled_rows
from assay.runs import new_run, write_summary


@dataclass(frozen=True)
class Scenario:
    issues: int  # usable test issues
    k: int  # patches per issue
    rate: float  # share of wrong patches
    rho: float  # correlation of labels within an issue
    auc: tuple[float | None, float]  # reference and new system; None is a constant score (B0)
    margin: float


def weighted_ap(order: Sequence[int], y: Sequence[int], w: Sequence[int]) -> float:
    """Average precision when pair i occurs w[i] times; `order` is by descending score, no ties."""
    tp = seen = 0
    ap = 0.0
    for i in order:
        if w[i]:
            seen += w[i]
            if y[i]:
                tp += w[i]
                ap += w[i] * tp / seen
    return ap / tp if tp else math.nan


def decide(d: float, lo: float, hi: float, margin: float) -> str:
    if d >= margin and lo > 0:
        return "supported"
    return "refuted" if hi < margin else "inconclusive"


def cluster_fit(labels: Sequence[Sequence[int]]) -> tuple[float, float]:
    """(share wrong, correlation of two patches of one issue), by moments."""
    flat = [v for g in labels for v in g]
    p = fmean(flat)
    pairs = sum(len(g) * (len(g) - 1) // 2 for g in labels)
    both = sum(sum(g) * (sum(g) - 1) // 2 for g in labels)
    return p, (both / pairs - p * p) / (p * (1 - p))


def draw_labels(rng: random.Random, k: int, rate: float, rho: float) -> list[int]:
    size = (1 - rho) / rho
    p = rng.betavariate(rate * size, (1 - rate) * size)
    return [int(rng.random() < p) for _ in range(k)]


def draw_scores(
    rng: random.Random,
    labels: Sequence[Sequence[int]],
    auc: tuple[float | None, float],
    same_issue: float,
    shared: float,
) -> tuple[list[float], list[float]]:
    shift = [math.sqrt(2) * NormalDist().inv_cdf(a) if a is not None else 0.0 for a in auc]
    own, other = math.sqrt(shared), math.sqrt(1 - shared)

    def two() -> tuple[float, float]:
        common = rng.gauss(0, 1)
        return own * common + other * rng.gauss(0, 1), own * common + other * rng.gauss(0, 1)

    out: tuple[list[float], list[float]] = ([], [])
    for group in labels:
        issue = two()
        for label in group:
            pair = two()
            for j in (0, 1):
                noise = math.sqrt(same_issue) * issue[j] + math.sqrt(1 - same_issue) * pair[j]
                out[j].append(noise + shift[j] * label)
    return out


def _one(
    sc: Scenario, resamples: int, same_issue: float, shared: float, rng: random.Random
) -> tuple[str, float, float, int]:
    """(decision, difference, interval width, wrong patches) on one made-up test set."""
    labels = [draw_labels(rng, sc.k, sc.rate, sc.rho) for _ in range(sc.issues)]
    y = [v for g in labels for v in g]
    if not any(y):
        return "inconclusive", math.nan, math.nan, 0
    a, b = draw_scores(rng, labels, sc.auc, same_issue, shared)
    orders = [sorted(range(len(y)), key=lambda i: -s[i]) for s in (a, b)]

    def diff(w: Sequence[int]) -> float:
        new = weighted_ap(orders[1], y, w)
        if sc.auc[0] is not None:
            return new - weighted_ap(orders[0], y, w)
        return new - sum(wi for wi, yi in zip(w, y, strict=True) if yi) / sum(w)

    d = diff([1] * len(y))
    draws = []
    for _ in range(resamples):
        times = Counter(rng.choices(range(sc.issues), k=sc.issues))
        v = diff([times[g] for g in range(sc.issues) for _ in range(sc.k)])
        if not math.isnan(v):
            draws.append(v)
    tail = (1 - PRIMARY) / 2
    lo, hi = percentile(draws, tail), percentile(draws, 1 - tail)
    return decide(d, lo, hi, sc.margin), d, hi - lo, sum(y)


def simulate(
    sc: Scenario, sims: int, resamples: int, same_issue: float, shared: float, seed: int
) -> dict[str, float]:
    rng = random.Random(f"{seed}:{sc}")
    got = [_one(sc, resamples, same_issue, shared, rng) for _ in range(sims)]
    verdicts = Counter(g[0] for g in got)
    ok = [g for g in got if not math.isnan(g[1])]
    return {
        **{v: verdicts[v] / sims for v in ("supported", "inconclusive", "refuted")},
        "mean_difference": fmean(g[1] for g in ok),
        "median_interval_width": median(g[2] for g in ok),
        "median_wrong": median(g[3] for g in got),
    }


def main(config_path: Path = Path("config/power.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    by_issue: dict[str, list[int]] = defaultdict(list)
    for r in labelled_rows(Path(cfg["labels"])):
        by_issue[r.instance_id].append(r.label)
    dev_rate, rho = cluster_fit(list(by_issue.values()))
    rates = {"dev": dev_rate, **cfg["other_rates"]}
    keys, scenarios = [], []
    for size, (rate_name, rate), effect in product(cfg["sizes"], rates.items(), cfg["effects"]):
        ref, new = effect["auc"]
        keys.append((size["name"], rate_name, effect["name"]))
        scenarios.append(
            Scenario(size["issues"], size["k"], rate, rho, (ref, new), effect["margin"])
        )
    fixed = (cfg["sims"], cfg["resamples"], cfg["same_issue"], cfg["shared"], cfg["seed"])
    run_dir = new_run(cfg, cfg["seed"])
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        jobs = [pool.submit(simulate, sc, *fixed) for sc in scenarios]
        results = [j.result() for j in jobs]
    rows: list[dict[str, Any]] = [
        {"size": s, "rate_name": r, "effect": e, **asdict(sc), **res}
        for (s, r, e), sc, res in zip(keys, scenarios, results, strict=True)
    ]
    with (run_dir / "outputs" / "power.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    write_summary(run_dir, {"dev_rate": dev_rate, "dev_rho": rho, "scenarios": len(rows)})
    print(run_dir)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
