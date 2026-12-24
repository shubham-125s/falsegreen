from __future__ import annotations

import pytest

from falsegreen.eval import stage3_checks as sc

OK, BAD, OTHER = ("ok", "1"), ("AssertionError", ""), ("ok", "2")


@pytest.mark.parametrize(
    ("base", "mine", "votes", "want"),
    [
        (BAD, OK, [BAD, BAD, OK], "majority behaves like the unfixed code"),
        (BAD, OK, [OTHER, OTHER, OK], "majority changed the behaviour"),
        (BAD, BAD, [OK, OK, OK], "majority changed the behaviour"),
        (BAD, OK, [OK, OK, BAD], None),  # agrees with the majority
        (BAD, OK, [BAD, BAD], None),  # too few votes
        (BAD, OK, [BAD, BAD, OTHER, OTHER], None),  # no majority
        (None, OK, [BAD, BAD, BAD], "base is unstable"),
        (BAD, None, [BAD, BAD, BAD], None),
    ],
)
def test_majority_cases(base: sc.Seen, mine: sc.Seen, votes: list[sc.Result], want: str) -> None:
    assert sc.majority_case(base, mine, votes) == want


def test_scores_at_a_strength_use_only_the_other_folds() -> None:
    # x marks the wrong pairs in fold 0 and the correct ones in fold 1, so a pair scored by the
    # other fold's model must be ranked the wrong way round
    fold = [i % 2 for i in range(16)]
    y = [int(i % 8 < 4) for i in range(16)]
    rows = [
        {"s.x": float(label if f == 0 else 1 - label)} for label, f in zip(y, fold, strict=True)
    ]
    groups = [f"g{i}" for i in range(16)]
    fold_of = dict(zip(groups, fold, strict=True))
    scores = sc.out_of_fold(rows, y, groups, ["s.x"], [1.0, 1.0], fold_of)
    for f in (0, 1):
        wrong = [s for s, label, g in zip(scores, y, fold, strict=True) if label and g == f]
        right = [s for s, label, g in zip(scores, y, fold, strict=True) if not label and g == f]
        assert max(wrong) < min(right)
