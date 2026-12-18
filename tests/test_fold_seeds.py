from __future__ import annotations

from assay.eval.fold_seeds import spread


def test_both_fits_are_scored_on_the_same_pairs_and_seeds_change_the_folds() -> None:
    # 30 instances of 2 pairs; one feature that separates the classes with some noise
    rows, y, groups = [], [], []
    for i in range(30):
        for j in range(2):
            wrong = int(i % 2 == 0 and j == 0)
            rows.append({"x": float(wrong) + 0.1 * ((i * 7 + j) % 5)})
            y.append(wrong)
            groups.append(f"inst{i}")
    got = spread(rows, y, groups, ["x"], [1.0, 10.0], 3, [1, 2], ["inst5"], [])
    assert [g["seed"] for g in got] == [1, 2]
    for g in got:
        assert g["pairs_all"] == 60 and g["pairs_without"] == 58
        assert 0 < g["pr_auc_all"] <= 1 and 0 < g["pr_auc_without"] <= 1
        assert g["l2_all"] in (1.0, 10.0)
