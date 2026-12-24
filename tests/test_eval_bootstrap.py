from __future__ import annotations

import math
from collections import Counter

import pytest

from falsegreen.eval import bootstrap as bs


def test_percentile_interpolates_linearly() -> None:
    # numpy's default (type 7): h = (n-1)q; 1..101 at q=.025 -> h=2.5 -> 3.5
    values = [float(v) for v in range(1, 102)]
    assert bs.percentile(values, 0.025) == pytest.approx(3.5)
    assert bs.percentile(values, 0.975) == pytest.approx(98.5)
    assert bs.percentile([7.0], 0.3) == 7.0


def test_levels_follow_the_preregistration() -> None:
    primary, secondary = bs.PRIMARY, bs.SECONDARY
    assert primary == pytest.approx(1 - 0.05 / 3)  # Bonferroni over H1-H3: 98.33%
    assert secondary == pytest.approx(0.95)


def test_resamples_draw_whole_instances() -> None:
    groups = ["a", "a", "a", "b", "c", "c"]  # pairs of one instance stay together
    sizes = {"a": 3, "b": 1, "c": 2}
    draws = bs.resample_instances(groups, n=200, seed=1)
    assert len(draws) == 200
    for idx in draws:
        per_instance = Counter(groups[i] for i in idx)
        assert all(k % sizes[g] == 0 for g, k in per_instance.items())
        assert sum(k // sizes[g] for g, k in per_instance.items()) == 3  # 3 instances drawn


def test_resamples_are_seeded() -> None:
    groups = ["a", "b", "c", "d"]
    assert bs.resample_instances(groups, 50, 7) == bs.resample_instances(groups, 50, 7)
    assert bs.resample_instances(groups, 50, 7) != bs.resample_instances(groups, 50, 8)


def test_interval_of_a_mean() -> None:
    values = [0.0, 1.0, 0.0, 1.0]
    draws = bs.resample_instances(["a", "b", "c", "d"], 500, 3)
    ci = bs.interval(lambda idx: sum(values[i] for i in idx) / len(idx), draws, 0.95, point=0.5)
    assert ci.point == 0.5
    assert 0.0 <= ci.lo < 0.5 < ci.hi <= 1.0
    assert ci.undefined == 0 and ci.level == 0.95
    assert ci.width == pytest.approx(ci.hi - ci.lo)


def test_undefined_resamples_are_counted_not_hidden() -> None:
    draws = [[0], [1], [0, 1]]
    stat = {(0,): math.nan, (1,): 1.0, (0, 1): 3.0}
    ci = bs.interval(lambda idx: stat[tuple(idx)], draws, 0.5, point=2.0)
    assert ci.undefined == 1
    assert ci.lo == pytest.approx(1.5)  # percentiles of the defined values [1.0, 3.0]
    assert ci.hi == pytest.approx(2.5)


def test_all_undefined_gives_nan_bounds() -> None:
    ci = bs.interval(lambda idx: math.nan, [[0], [1]], 0.95, point=math.nan)
    assert math.isnan(ci.lo) and math.isnan(ci.hi) and ci.undefined == 2


def test_paired_difference_of_a_system_with_itself_is_zero() -> None:
    values = [0.2, 0.9, 0.4]
    draws = bs.resample_instances(["a", "b", "c"], 100, 5)

    def mean(idx: list[int]) -> float:
        return sum(values[i] for i in idx) / len(idx)

    ci = bs.paired(mean, mean, draws, 0.95, point=0.0)
    assert (ci.lo, ci.hi) == (0.0, 0.0)


def test_paired_difference_is_taken_within_each_resample() -> None:
    # Hand-checked: per-resample a - b is 1, 2, 1, 2, so the 50% interval is [1, 2].
    # Unpaired resampling would mix a's and b's draws and give a different spread.
    a_vals, b_vals = [1.0, 3.0, 5.0], [0.0, 0.0, 4.0]
    draws = [[0, 0], [1, 2], [2, 2], [0, 1]]

    def mean(vals: list[float]) -> bs.Stat:
        return lambda idx: sum(vals[i] for i in idx) / len(idx)

    ci = bs.paired(mean(a_vals), mean(b_vals), draws, 0.5, point=1.0)
    assert (ci.lo, ci.hi, ci.undefined) == (1.0, 2.0, 0)
