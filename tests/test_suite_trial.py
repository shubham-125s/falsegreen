from __future__ import annotations

from falsegreen.eval.run import LabelRow
from falsegreen.eval.suite_trial import newest_per_repo


def test_the_trial_takes_the_highest_number_not_the_last_string() -> None:
    rows = [
        LabelRow(instance_id=i, repo=i[0], submitter="s", label=0) for i in ("a-9", "a-10", "b-2")
    ]
    assert [r.instance_id for r in newest_per_repo(rows)] == ["a-10", "b-2"]
