"""Evaluation metrics, as pre-registered (docs/PREREGISTRATION.md, Metrics).

Positive class: label 1 (wrong). A score is P(wrong): higher means more suspicious, and a
pair is flagged when its score is >= the threshold. Pure Python: the dev set has a few
hundred pairs, so no numerical library is needed. Undefined values are NaN (or None for
precision when nothing is flagged), never a made-up number.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

NAN = float("nan")


def _check(y: Sequence[int], s: Sequence[float]) -> None:
    if len(y) != len(s):
        raise ValueError(f"{len(y)} labels but {len(s)} scores")
    if any(v not in (0, 1) for v in y):
        raise ValueError("labels must be 0 or 1")
    if not all(math.isfinite(v) for v in s):
        raise ValueError("scores must be finite")


def _thresholds(y: Sequence[int], s: Sequence[float]) -> list[tuple[float, int, int]]:
    """(threshold, true positives, false positives) at each distinct score, highest first."""
    out: list[tuple[float, int, int]] = []
    tp = fp = 0
    for score, label in sorted(zip(s, y, strict=True), key=lambda t: -t[0]):
        tp, fp = tp + label, fp + (1 - label)
        if out and out[-1][0] == score:
            out[-1] = (score, tp, fp)  # a tie is one threshold
        else:
            out.append((score, tp, fp))
    return out


def average_precision(y: Sequence[int], s: Sequence[float]) -> float:
    """Step-wise AP: sum over thresholds of (R_n - R_n-1) * P_n (as sklearn)."""
    _check(y, s)
    pos = sum(y)
    if pos == 0 or pos == len(y):
        return NAN
    ap = prev_recall = 0.0
    for _, tp, fp in _thresholds(y, s):
        recall = tp / pos
        ap += (recall - prev_recall) * tp / (tp + fp)
        prev_recall = recall
    return ap


def pr_curve(y: Sequence[int], s: Sequence[float]) -> list[tuple[float, float]]:
    """(recall, precision) at each distinct threshold, highest threshold first."""
    _check(y, s)
    pos = sum(y)
    if pos == 0:
        return []
    return [(tp / pos, tp / (tp + fp)) for _, tp, fp in _thresholds(y, s)]


def roc_auc(y: Sequence[int], s: Sequence[float]) -> float:
    """P(score of a random positive > a random negative), ties counted as one half."""
    _check(y, s)
    pos = [v for v, label in zip(s, y, strict=True) if label == 1]
    neg = [v for v, label in zip(s, y, strict=True) if label == 0]
    if not pos or not neg:
        return NAN
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


@dataclass(frozen=True)
class OperatingPoint:
    threshold: float  # inf when nothing may be flagged
    flagged: int
    true_pos: int
    precision: float | None  # None when nothing is flagged
    recall: float
    false_alarm: float


def at_false_alarm(y: Sequence[int], s: Sequence[float], max_far: float) -> OperatingPoint:
    """The lowest threshold whose false-alarm rate (share of label-0 flagged) is <= max_far."""
    _check(y, s)
    pos, neg = sum(y), len(y) - sum(y)
    best = (math.inf, 0, 0)
    for t, tp, fp in _thresholds(y, s):  # thresholds descend, so the last valid one is lowest
        if (fp / neg if neg else 0.0) <= max_far:
            best = (t, tp, fp)
    t, tp, fp = best
    flagged = tp + fp
    return OperatingPoint(
        threshold=t,
        flagged=flagged,
        true_pos=tp,
        precision=tp / flagged if flagged else None,
        recall=tp / pos if pos else NAN,
        false_alarm=fp / neg if neg else NAN,
    )


@dataclass(frozen=True)
class Bin:
    count: int
    mean_score: float
    rate: float  # share of label 1 in the bin


def reliability(y: Sequence[int], p: Sequence[float], bins: int = 10) -> list[Bin]:
    """Equal-mass bins in order of score (stable, so input order breaks ties).

    Sizes follow numpy.array_split: the first n % bins bins get one extra pair. Empty bins
    (fewer pairs than bins) are dropped.
    """
    _check(y, p)
    order = sorted(range(len(p)), key=lambda i: p[i])
    size, extra = divmod(len(order), bins)
    out: list[Bin] = []
    start = 0
    for b in range(bins):
        n = size + (1 if b < extra else 0)
        idx = order[start : start + n]
        start += n
        if idx:
            out.append(
                Bin(
                    count=n,
                    mean_score=sum(p[i] for i in idx) / n,
                    rate=sum(y[i] for i in idx) / n,
                )
            )
    return out


def ece(y: Sequence[int], p: Sequence[float], bins: int = 10) -> float:
    """Expected calibration error over equal-mass bins, weighted by bin size."""
    if not y:
        return NAN
    return sum(b.count * abs(b.mean_score - b.rate) for b in reliability(y, p, bins)) / len(y)


def per_verdict(values: Sequence[float]) -> float:
    """Mean dollars or seconds per verdict."""
    return sum(values) / len(values) if values else NAN
