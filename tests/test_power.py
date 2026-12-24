from __future__ import annotations

import random

import pytest

from falsegreen.eval import power
from falsegreen.eval.bootstrap import decide
from falsegreen.eval.metrics import average_precision


def test_weighted_ap_equals_ap_of_the_resampled_pairs() -> None:
    rng = random.Random(3)
    y = [int(rng.random() < 0.3) for _ in range(40)]
    s = [rng.random() for _ in y]
    weights = [rng.randrange(4) for _ in y]
    idx = [i for i, w in enumerate(weights) for _ in range(w)]
    order = sorted(range(len(y)), key=lambda i: -s[i])
    assert power.weighted_ap(order, y, weights) == pytest.approx(
        average_precision([y[i] for i in idx], [s[i] for i in idx])
    )


@pytest.mark.parametrize(
    ("d", "lo", "hi", "verdict"),
    [
        (0.12, 0.01, 0.30, "supported"),
        (0.12, -0.01, 0.30, "inconclusive"),
        (0.08, 0.01, 0.30, "inconclusive"),  # a gain, but the point estimate misses the margin
        (0.02, -0.03, 0.09, "refuted"),
    ],
)
def test_decision_is_the_preregistered_rule(d: float, lo: float, hi: float, verdict: str) -> None:
    assert decide(d, lo, hi, margin=0.10) == verdict


def test_cluster_estimate_on_known_tables() -> None:
    # every instance all wrong or all right: fully clustered
    rate, rho = power.cluster_fit([[1, 1, 1], [0, 0, 0], [0, 0, 0], [0, 0, 0]])
    assert rate == pytest.approx(0.25)
    assert rho == pytest.approx(1.0)


def test_simulated_labels_have_the_requested_rate_and_clustering() -> None:
    rng = random.Random(1)
    labels = [power.draw_labels(rng, 3, rate=0.1, rho=0.5) for _ in range(20_000)]
    rate, rho = power.cluster_fit(labels)
    assert rate == pytest.approx(0.1, abs=0.01)
    assert rho == pytest.approx(0.5, abs=0.04)


def test_simulated_scores_have_the_requested_auc() -> None:
    from falsegreen.eval.metrics import roc_auc

    rng = random.Random(1)
    labels = [power.draw_labels(rng, 3, rate=0.5, rho=0.2) for _ in range(1500)]
    a, b = power.draw_scores(rng, labels, auc=(0.7, 0.9), same_issue=0.5, shared=0.5)
    y = [v for group in labels for v in group]
    assert roc_auc(y, a) == pytest.approx(0.7, abs=0.03)
    assert roc_auc(y, b) == pytest.approx(0.9, abs=0.03)


def test_a_large_gain_is_supported_on_a_large_sample() -> None:
    sc = power.Scenario(issues=300, k=3, rate=0.2, rho=0.3, auc=(None, 0.95), margin=0.10)
    got = power.simulate(sc, sims=10, resamples=200, same_issue=0.5, shared=0.5, seed=1)
    assert got["supported"] == 1.0


def test_simulation_is_seeded() -> None:
    sc = power.Scenario(issues=30, k=3, rate=0.2, rho=0.3, auc=(0.7, 0.9), margin=0.05)
    runs = [power.simulate(sc, 5, 50, 0.5, 0.5, seed=4) for _ in range(2)]
    assert runs[0] == runs[1]
