"""Instance-level bootstrap (docs/PREREGISTRATION.md, Metrics: Uncertainty).

Resamples instances, not pairs, because the candidates of one instance are correlated.
2,000 resamples with seed 20261206 in the eval config. Percentile intervals, interpolated
linearly between order statistics (numpy's default). A resample where a statistic is
undefined (for example no positive left) is counted in `undefined`, not silently dropped.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

PRIMARY = 1 - 0.05 / 3  # Bonferroni over the three primary hypotheses: 98.33%
SECONDARY = 0.95  # ablations and secondary metrics

Stat = Callable[[list[int]], float]


def percentile(values: Sequence[float], q: float) -> float:
    xs = sorted(values)
    h = (len(xs) - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (h - lo) * (xs[hi] - xs[lo])


def resample_instances(groups: Sequence[str], n: int, seed: int) -> list[list[int]]:
    """n resamples; each draws as many instances as there are, with replacement, and
    returns the pair indices of the drawn instances (in draw order)."""
    members: dict[str, list[int]] = {}
    for i, g in enumerate(groups):
        members.setdefault(g, []).append(i)
    names = sorted(members)
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        idx: list[int] = []
        for _ in names:
            idx += members[names[rng.randrange(len(names))]]
        out.append(idx)
    return out


@dataclass(frozen=True)
class Interval:
    point: float
    lo: float
    hi: float
    level: float
    undefined: int  # resamples where the statistic was NaN

    @property
    def width(self) -> float:
        return self.hi - self.lo


def _interval(values: list[float], level: float, point: float) -> Interval:
    ok = [v for v in values if not math.isnan(v)]
    tail = (1 - level) / 2
    lo = percentile(ok, tail) if ok else math.nan
    hi = percentile(ok, 1 - tail) if ok else math.nan
    return Interval(point, lo, hi, level, len(values) - len(ok))


def interval(stat: Stat, draws: Sequence[list[int]], level: float, point: float) -> Interval:
    return _interval([stat(idx) for idx in draws], level, point)


def paired(a: Stat, b: Stat, draws: Sequence[list[int]], level: float, point: float) -> Interval:
    """CI of a - b, both computed on the same resamples."""
    return _interval([a(idx) - b(idx) for idx in draws], level, point)


def decide(d: float, lo: float, hi: float, margin: float) -> str:
    """The pre-registered rule of H1 and H2. It decides them only on the M7 test run."""
    if math.isnan(lo) or math.isnan(hi):
        return "undefined"
    if d >= margin and lo > 0:
        return "supported"
    return "refuted" if hi < margin else "inconclusive"


def decide_cheaper(lo: float, hi: float, margin: float, cost_share: float) -> str:
    """The pre-registered rule of H3: not worse than `margin` (negative), at half the cost."""
    if cost_share > 0.5 or hi < margin:
        return "refuted"
    if math.isnan(lo) or math.isnan(hi):
        return "undefined"
    return "supported" if lo > margin else "inconclusive"
