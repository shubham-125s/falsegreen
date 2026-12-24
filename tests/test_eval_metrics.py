"""Metric functions against hand-computed values (M3 acceptance 1).

Label 1 = wrong (the positive class); a score is P(wrong), higher = more suspicious.
"""

from __future__ import annotations

import math

import pytest

from falsegreen.eval import metrics as m


def test_average_precision_step_wise() -> None:
    # sorted by score: 0.9(1) 0.8(0) 0.7(1) 0.1(0)
    # thresholds: R .5 P 1 | R .5 P .5 | R 1 P 2/3 | R 1 P .5
    # AP = sum (R_n - R_n-1) P_n = .5*1 + 0 + .5*(2/3) + 0 = 5/6
    assert m.average_precision([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1]) == pytest.approx(5 / 6)


def test_average_precision_groups_tied_scores() -> None:
    # one threshold for the tie: R 1, P 1/2
    assert m.average_precision([1, 0], [0.5, 0.5]) == pytest.approx(0.5)
    # a tie of a positive and a negative above another positive:
    # 0.8{1,0}: R .5 P .5 | 0.2{1}: R 1 P 2/3 -> .5*.5 + .5*(2/3) = 7/12
    assert m.average_precision([1, 0, 1], [0.8, 0.8, 0.2]) == pytest.approx(7 / 12)


def test_constant_score_gets_the_share_of_positives() -> None:
    # B0 scores every pair 0: AP = prevalence (PREREGISTRATION, Metrics)
    assert m.average_precision([1, 0, 0, 0], [0.0] * 4) == pytest.approx(0.25)
    assert m.roc_auc([1, 0, 0, 0], [0.0] * 4) == pytest.approx(0.5)


def test_pr_curve_points() -> None:
    pts = m.pr_curve([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1])
    assert pts == [(0.5, 1.0), (0.5, 0.5), (1.0, pytest.approx(2 / 3)), (1.0, 0.5)]
    assert m.pr_curve([1, 0, 0, 0], [0.0] * 4) == [(1.0, 0.25)]  # B0: one point


def test_undefined_without_both_classes() -> None:
    assert math.isnan(m.average_precision([0, 0], [0.1, 0.2]))
    assert math.isnan(m.roc_auc([1, 1], [0.1, 0.2]))


def test_roc_auc_counts_ties_as_half() -> None:
    # pos {.9,.7} vs neg {.8,.1}: .9>.8, .9>.1, .7<.8, .7>.1 -> 3/4
    assert m.roc_auc([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1]) == pytest.approx(0.75)
    # pos {.5} vs neg {.5,.2}: tie 0.5 + win 1 -> 1.5/2
    assert m.roc_auc([1, 0, 0], [0.5, 0.5, 0.2]) == pytest.approx(0.75)


def test_operating_point_at_ten_percent_false_alarms() -> None:
    neg = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.95]
    pos = [0.9, 0.85]
    y = [0] * 10 + [1, 1]
    # at most 1 of 10 negatives may be flagged: lowest such threshold is 0.85,
    # which flags {.85, .9, .95}: TP 2, FP 1 -> precision 2/3, recall 1, FAR .1
    op = m.at_false_alarm(y, neg + pos, 0.10)
    assert op.threshold == pytest.approx(0.85)
    assert (op.flagged, op.true_pos) == (3, 2)
    assert op.precision == pytest.approx(2 / 3)
    assert op.recall == pytest.approx(1.0)
    assert op.false_alarm == pytest.approx(0.1)


def test_operating_point_that_flags_nothing_has_no_precision() -> None:
    # B0: every score 0, so any threshold that flags anything flags every negative
    op = m.at_false_alarm([1, 0, 0, 0], [0.0] * 4, 0.10)
    assert math.isinf(op.threshold) and op.flagged == 0
    assert op.precision is None
    assert op.recall == 0.0 and op.false_alarm == 0.0


def test_ece_with_equal_mass_bins() -> None:
    # 2 bins of 2: {.1,.2} mean p .15 vs rate 0 -> .15; {.7,.9} .8 vs 1 -> .2
    # ECE = .5*.15 + .5*.2 = .175
    assert m.ece([0, 0, 1, 1], [0.1, 0.2, 0.7, 0.9], bins=2) == pytest.approx(0.175)
    # B0 predicts 0 everywhere, so ECE = the share of positives
    assert m.ece([1, 0, 0, 0], [0.0] * 4, bins=10) == pytest.approx(0.25)


def test_equal_mass_bins_split_like_array_split() -> None:
    # 5 pairs in 2 bins: sizes 3 and 2, filled in order of score
    curve = m.reliability([0, 1, 0, 1, 1], [0.5, 0.1, 0.3, 0.9, 0.7], bins=2)
    assert [b.count for b in curve] == [3, 2]
    # bin 1 = scores .1(1) .3(0) .5(0): mean p .3, rate 1/3
    assert curve[0].mean_score == pytest.approx(0.3)
    assert curve[0].rate == pytest.approx(1 / 3)
    # bin 2 = .7(1) .9(1): mean p .8, rate 1
    assert curve[1].mean_score == pytest.approx(0.8)
    assert curve[1].rate == pytest.approx(1.0)


def test_fewer_pairs_than_bins_drops_empty_bins() -> None:
    assert [b.count for b in m.reliability([0, 1], [0.2, 0.8], bins=10)] == [1, 1]


def test_cost_and_time_per_verdict() -> None:
    assert m.per_verdict([0.0, 0.5, 1.0]) == pytest.approx(0.5)
    assert math.isnan(m.per_verdict([]))


def test_mismatched_lengths_are_rejected() -> None:
    with pytest.raises(ValueError):
        m.average_precision([1, 0], [0.5])


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_scores_are_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        m.average_precision([1, 0], [bad, 0.1])
