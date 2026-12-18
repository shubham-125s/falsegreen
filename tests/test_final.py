from __future__ import annotations

import json
from pathlib import Path

import pytest

from assay.eval import final
from assay.eval.verifiers import Pair, Prediction
from tests.test_eval_run import CFG, load_pair, write_labels

WRONG = {("sympy__sympy-1", "s1"), ("pytest-dev__pytest-3", "s1")}


class Fake:
    """Scores a pair from its key only; a perfect system flags the wrong patches."""

    def __init__(self, name: str, perfect: bool, dollars: float = 0.0) -> None:
        self.name, self.perfect, self.dollars = name, perfect, dollars

    def predict(self, pair: Pair) -> Prediction:
        key = (pair.instance.instance_id, pair.candidate.submitter)
        p = 0.9 if self.perfect and key in WRONG else 0.1
        return Prediction(
            instance_id=key[0], submitter=key[1], p_wrong=p, verdict="review",
            replayed_dollars=self.dollars,
        )  # fmt: skip


def fakes() -> dict[str, object]:
    names = ["b0", "b1", *[s for g in final.GROUPS.values() for s in g]]
    cost = {"b1": 0.02, "cascade": 0.005}
    return {
        n: (lambda n=n: Fake(n, perfect=n not in ("b0", "b1", "stages12"), dollars=cost.get(n, 0)))
        for n in names
    }


def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(final, "git_sha", lambda: "abc")
    labels = write_labels(tmp_path / "labels.csv")
    make: dict[str, object] = fakes()
    return final.run_final(dict(CFG), make, load_pair, labels, tmp_path / "runs")  # type: ignore[arg-type]


def test_scores_every_system_and_decides_the_hypotheses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = run(tmp_path, monkeypatch)
    summary = json.loads((out / "summary.json").read_text("utf-8"))
    # stages12 is as blind as b0 and stages123 perfect: H1 cannot hold; H3 at a quarter of B1's cost
    assert summary["h1"] == "refuted"
    assert summary["h3"] == "supported"
    assert summary["comparisons"]["b1"]["cost_share"] == pytest.approx(0.25)
    assert set(summary) == {"h1", "h2", "h3", "comparisons"}
    for name in fakes():
        assert (out / "systems" / name / "report" / "report.md").exists()
    assert "on test" in (out / "report" / "comparisons.md").read_text("utf-8")


def test_runs_only_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = run(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match=first.name):
        run(tmp_path, monkeypatch)


def test_refuses_uncommitted_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(final, "git_sha", lambda: "abc-dirty")
    with pytest.raises(SystemExit, match="commit"):
        final.run_final(dict(CFG), {}, load_pair, tmp_path / "x.csv", tmp_path / "runs")
    assert not (tmp_path / "runs").exists()


def test_every_system_has_a_verifier() -> None:
    made = final.systems(Path("config/verifier_stages.yaml"))
    assert {"b0", "b1", *[s for g in final.GROUPS.values() for s in g]} <= set(made)
