"""Stage 3 in the stage run, the combiner and the cost of a verdict."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from falsegreen.eval import run as er
from falsegreen.eval.fit_combiner import load_features, select_features
from falsegreen.eval.stage_run import run_stages, select_rows
from falsegreen.eval.verifiers import B0, Pair, Prediction, StagesVerifier
from falsegreen.stages.base import StageContext, StageResult
from falsegreen.stages.combine import CrossFit, Logistic
from tests.test_eval_run import CFG, load_pair, write_labels
from tests.test_stage_run import load, row

NAMES = ["diff.change_missing", "diff.consensus_differs", "static.x", "suite.files_lost", "suite.y"]


def test_a_variant_takes_whole_stages_or_one_signal() -> None:
    assert select_features(NAMES, ["static", "suite"], ["suite.files_lost"]) == [
        "static.x", "suite.y",
    ]  # fmt: skip
    assert select_features(NAMES, ["static", "diff.change"], []) == [
        "diff.change_missing", "static.x",
    ]  # fmt: skip
    assert select_features(NAMES, ["diff"], []) == NAMES[:2]


def test_a_variant_entry_that_matches_nothing_is_an_error() -> None:
    with pytest.raises(ValueError, match=r"diff\.chnge"):
        select_features(NAMES, ["static", "diff.chnge"], [])


def _stage_file(root: Path, stage: str, subs: list[str]) -> Path:
    (root / "outputs").mkdir(parents=True)
    lines = [
        json.dumps({"instance_id": "i", "submitter": s, "stages": {stage: {"features": {"f": 1}}}})
        for s in subs
    ]
    (root / "outputs" / "stages.jsonl").write_text("\n".join(lines), "utf-8")
    return root


def test_features_of_several_stage_runs_are_joined(tmp_path: Path) -> None:
    a = _stage_file(tmp_path / "a", "static", ["s1", "s2"])
    b = _stage_file(tmp_path / "b", "diff", ["s2", "s1"])
    assert load_features(a, b)["i", "s1"] == {"static.f": 1, "diff.f": 1}


def test_stage_runs_on_different_pairs_are_not_joined(tmp_path: Path) -> None:
    a = _stage_file(tmp_path / "a", "static", ["s1", "s2"])
    b = _stage_file(tmp_path / "b", "diff", ["s1"])
    with pytest.raises(ValueError, match="different pairs"):
        load_features(a, b)


def test_a_run_can_be_limited_to_named_instances() -> None:
    rows = [row("a", "r", "s"), row("b", "r", "s")]
    assert select_rows(rows, None) == rows
    assert select_rows(rows, ["b"]) == rows[1:]
    with pytest.raises(ValueError, match="zz"):
        select_rows(rows, ["b", "zz"])


class Paid:
    name = "diff"

    def run(self, instance: object, candidate: object, context: StageContext) -> StageResult:
        return StageResult(
            score=0.0, features={"x": 1.0}, seconds=1.0, evidence=[], usd=0.05, replayed_usd=0.02
        )


def test_stage_lines_keep_the_cost(tmp_path: Path) -> None:
    out = tmp_path / "stages.jsonl"
    run_stages([("a", "r", "s")], load, [Paid()], StageContext(), 1, out)
    assert json.loads(out.read_text("utf-8"))["stages"]["diff"]["usd"] == 0.05


def test_a_cached_model_reply_is_not_a_free_verdict(tmp_path: Path) -> None:
    m = Logistic(coef={"diff.x": 0.0}, mean={"diff.x": 0.0}, scale={"diff.x": 1.0}, intercept=0, l2=1)  # fmt: skip # noqa: E501
    v = StagesVerifier("v", [Paid()], StageContext(), CrossFit(final=m, folds=[], fold_of={}))
    assert v.predict(load_pair("x", "r", "a")).replayed_dollars == 0.02

    class Replays:
        name = "replays"

        def predict(self, pair: Pair) -> Prediction:
            return B0().predict(pair).model_copy(update={"replayed_dollars": 0.02})

    labels = write_labels(tmp_path / "dev.csv")
    er.run_eval(CFG, Replays(), labels, load_pair, tmp_path / "run", ledger=tmp_path / "none")
    with (tmp_path / "run" / "outputs" / "predictions.csv").open(encoding="utf-8") as f:
        assert {r["dollars"] for r in csv.DictReader(f)} == {"0.02"}
