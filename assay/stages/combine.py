"""The combiner: stage features -> P(wrong), by L2 logistic regression (pre-registered).

Pure Python (D-023). Features are standardised with the training rows' mean and deviation; the
penalty is l2/2 * |w|^2 on the standardised weights, added to the summed log loss; the intercept
is not penalised. No class weights, so the outputs stay probabilities.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

Features = Mapping[str, float]


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


class Logistic(BaseModel):
    model_config = ConfigDict(frozen=True)
    coef: dict[str, float]  # per standard deviation of the feature, so they are comparable
    mean: dict[str, float]
    scale: dict[str, float]  # 0 for a feature that was constant in training: ignored
    intercept: float
    l2: float
    log_counts: list[str] = []  # read as log(1 + value); empty in the models of M4 to M6

    def prob(self, x: Features) -> float:
        x = _logged(x, self.log_counts)
        z = self.intercept
        for name, w in self.coef.items():
            if self.scale[name]:
                z += w * (x[name] - self.mean[name]) / self.scale[name]
        return _sigmoid(z)


def _logged(x: Features, log_counts: Sequence[str]) -> Features:
    return {**x, **{f: math.log1p(x[f]) for f in log_counts if f in x}} if log_counts else x


class CrossFit(BaseModel):
    """One model per fold, each trained without that fold's instances, and one on all of them."""

    model_config = ConfigDict(frozen=True)
    final: Logistic
    folds: list[Logistic]
    fold_of: dict[str, int]  # training instance -> the fold that left it out

    def model_for(self, instance_id: str) -> Logistic:
        """Never the model that saw the instance's labels."""
        fold = self.fold_of.get(instance_id)
        return self.final if fold is None else self.folds[fold]


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination; the matrix is symmetric and positive definite."""
    n = len(b)
    m = [[*row, v] for row, v in zip(a, b, strict=True)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        for r in range(c + 1, n):
            if f := m[r][c] / m[c][c]:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in reversed(range(n)):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def fit(
    rows: Sequence[Features],
    y: Sequence[int],
    names: Sequence[str],
    l2: float,
    log_counts: Sequence[str] = (),
) -> Logistic:
    """Newton's method with step halving on the penalised log loss."""
    if not 0 < sum(y) < len(y):
        raise ValueError("training data needs both classes")
    rows = [_logged(r, log_counts) for r in rows]
    n = len(rows)
    mean = {f: sum(r[f] for r in rows) / n for f in names}
    sd = {f: math.sqrt(sum((r[f] - mean[f]) ** 2 for r in rows) / n) for f in names}
    scale = {f: s if s > 1e-12 else 0.0 for f, s in sd.items()}
    used = [f for f in names if scale[f]]
    x = [[1.0, *((r[f] - mean[f]) / scale[f] for f in used)] for r in rows]
    k = len(used) + 1

    def loss(w: list[float]) -> float:
        total = l2 / 2 * sum(v * v for v in w[1:])
        for row, label in zip(x, y, strict=True):
            z = sum(a * b for a, b in zip(row, w, strict=True))
            total += max(z, 0.0) - label * z + math.log1p(math.exp(-abs(z)))
        return total

    rate = sum(y) / n
    w = [math.log(rate / (1 - rate))] + [0.0] * (k - 1)
    now = loss(w)
    for _ in range(200):
        grad = [0.0] + [l2 * v for v in w[1:]]
        hess = [[l2 if i == j and i else 0.0 for j in range(k)] for i in range(k)]
        for row, label in zip(x, y, strict=True):
            p = _sigmoid(sum(a * b for a, b in zip(row, w, strict=True)))
            h = max(p * (1 - p), 1e-12)
            for i in range(k):
                grad[i] += (p - label) * row[i]
                hi, hr = hess[i], h * row[i]
                for j in range(k):
                    hi[j] += hr * row[j]
        if max(abs(g) for g in grad) < 1e-9:
            break
        step, size = _solve(hess, grad), 1.0
        while size > 1e-10:
            trial = [a - size * s for a, s in zip(w, step, strict=True)]
            if (new := loss(trial)) <= now:
                w, now = trial, new
                break
            size /= 2
        else:
            break  # no step improves: at the minimum, up to rounding
    weights = dict(zip(used, w[1:], strict=True))
    return Logistic(
        coef={f: weights.get(f, 0.0) for f in names},
        mean=mean,
        scale=scale,
        intercept=w[0],
        l2=l2,
        log_counts=[f for f in log_counts if f in names],
    )


def folds(groups: Sequence[str], k: int, seed: int) -> dict[str, int]:
    """instance -> fold: a seeded shuffle of the sorted instances, dealt in turn."""
    names = sorted(set(groups))
    random.Random(seed).shuffle(names)
    return {g: i % k for i, g in enumerate(names)}


def choose_l2(
    rows: Sequence[Features],
    y: Sequence[int],
    groups: Sequence[str],
    names: Sequence[str],
    grid: Sequence[float],
    k: int,
    seed: int,
    log_counts: Sequence[str] = (),
) -> float:
    """The strength with the lowest held-out log loss over k folds; a tie takes the stronger."""
    fold_of = folds(groups, k, seed)

    def held_out(l2: float) -> float:
        total = 0.0
        for f in range(k):
            train = [i for i, g in enumerate(groups) if fold_of[g] != f]
            model = fit([rows[i] for i in train], [y[i] for i in train], names, l2, log_counts)
            for i, g in enumerate(groups):
                if fold_of[g] == f:
                    p = min(max(model.prob(rows[i]), 1e-12), 1 - 1e-12)
                    total -= math.log(p if y[i] else 1 - p)
        return total

    return min(sorted(grid, reverse=True), key=held_out)
