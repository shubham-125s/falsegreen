"""Pairs for which a stage gives no evidence (pre-registration, deviations log, 2026-12-16)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from falsegreen.eval import run as er
from falsegreen.eval.fit_combiner import evidence_rows, load_features
from falsegreen.eval.run import LabelRow
from falsegreen.eval.verifiers import (
    NO_GAPS,
    Cascade,
    Gaps,
    JudgeVerifier,
    Pair,
    Prediction,
    Router,
    StagesVerifier,
    load_gaps,
    pairs_without_evidence,
)
from falsegreen.stages.base import Stage, StageContext, StageError, StageResult
from falsegreen.stages.combine import CrossFit, Logistic
from tests.test_eval_run import CFG, load_pair, write_labels

PAIR = load_pair("i", "o/r", "s")
GAPS = Gaps(share_wrong=0.06, pairs=frozenset({("i", "s")}))
ROUTER = Router(escalate_at=0.5, t_trust=0.1, t_reject=0.9, commit="c", run="r", combiner_run="m")


class Broken:
    name = "judge"

    def run(self, instance: object, candidate: object, context: StageContext) -> StageResult:
        raise StageError("no evidence")


class Fine:
    name = "judge"

    def run(self, instance: object, candidate: object, context: StageContext) -> StageResult:
        return StageResult(score=0.4, features={"f": 1.0}, seconds=2.0, evidence=[])


def stages_verifier(stage: Stage, p_odds: float, gaps: Gaps = NO_GAPS) -> StagesVerifier:
    m = Logistic(coef={}, mean={}, scale={}, intercept=p_odds, l2=1)
    cf = CrossFit(final=m, folds=[], fold_of={})
    return StagesVerifier("v", [stage], StageContext(), cf, gaps)


def test_a_recorded_gap_gets_the_dev_share_and_review() -> None:
    for v in (
        stages_verifier(Broken(), 5.0, GAPS),
        JudgeVerifier("b1", [Broken()], StageContext(), GAPS),
    ):
        p = v.predict(PAIR)
        assert (p.p_wrong, p.verdict, p.no_evidence) == (0.06, "review", True)


def test_an_unrecorded_gap_still_stops_the_run() -> None:
    with pytest.raises(StageError):
        stages_verifier(Broken(), 0.0).predict(PAIR)
    with pytest.raises(StageError):
        JudgeVerifier("b1", [Broken()], StageContext()).predict(PAIR)


def test_the_cascade_says_review_whatever_its_thresholds() -> None:
    # 0.06 is below t_trust: the thresholds must not turn missing evidence into "trust"
    no_suite = Cascade(stages_verifier(Broken(), 0.0, GAPS), stages_verifier(Fine(), 9.0), ROUTER)
    no_judge = Cascade(stages_verifier(Fine(), 1.0), stages_verifier(Broken(), 0.0, GAPS), ROUTER)
    for c in (no_suite, no_judge):
        p = c.predict(PAIR)
        assert (p.p_wrong, p.verdict, p.no_evidence) == (0.06, "review", True)


def test_a_missing_judge_reply_does_not_matter_below_the_escalation_threshold() -> None:
    c = Cascade(stages_verifier(Fine(), -9.0), stages_verifier(Broken(), 0.0, GAPS), ROUTER)
    p = c.predict(PAIR)
    assert (p.verdict, p.no_evidence) == ("trust", False)


def stage_run(root: Path, rows: dict[str, dict[str, object] | None], reason: str = "") -> Path:
    (root / "outputs").mkdir(parents=True)
    lines = [
        json.dumps({"instance_id": "i", "submitter": s, "stages": got, "reason": reason})
        for s, got in rows.items()
    ]
    (root / "outputs" / "stages.jsonl").write_text("\n".join(lines), "utf-8")
    return root


def test_gaps_are_read_from_the_runs(tmp_path: Path) -> None:
    run = stage_run(tmp_path / "a", {"s": None, "t": {"judge": {}}}, "no evidence, exit 1")
    assert pairs_without_evidence([run]) == {("i", "s")}


def test_a_call_that_was_never_sent_is_not_a_gap(tmp_path: Path) -> None:
    run = stage_run(tmp_path / "a", {"s": None}, "run budget: spent $1; call not sent")
    with pytest.raises(ValueError, match="never sent"):
        pairs_without_evidence([run])


@pytest.mark.parametrize(
    "reason",
    [
        "Bedrock call failed: ThrottlingException: Too many requests",
        "Bedrock call failed: ConnectionClosedError: Connection was closed",
        "Bedrock call failed: EndpointConnectionError: Could not connect",
        "Bedrock call failed: ClientError: An error occurred (ExpiredTokenException)",
    ],
)
def test_a_passing_failure_is_not_a_gap_until_rerun(tmp_path: Path, reason: str) -> None:
    run = stage_run(tmp_path / "a", {"s": None}, reason)
    with pytest.raises(ValueError, match="rerun"):
        pairs_without_evidence([run])


def test_a_failure_of_the_reply_itself_is_a_gap(tmp_path: Path) -> None:
    run = stage_run(tmp_path / "a", {"s": None}, "no structured output: stop_reason=max_tokens")
    assert pairs_without_evidence([run]) == {("i", "s")}


def test_a_pair_with_a_gap_is_left_out_of_the_fit_but_an_unknown_one_is_an_error(
    tmp_path: Path,
) -> None:
    a = stage_run(tmp_path / "a", {s: {"static": {"features": {"f": 1}}} for s in "st"})
    b = stage_run(tmp_path / "b", {"s": {"judge": {"features": {"g": 2}}}, "t": None})

    def row(sub: str) -> LabelRow:
        return LabelRow(instance_id="i", repo="o/r", submitter=sub, label=0)

    got = evidence_rows([row("s"), row("t")], load_features(a, b))
    assert got == [(row("s"), {"static.f": 1, "judge.g": 2})]
    with pytest.raises(KeyError):
        evidence_rows([row("u")], load_features(a, b))


def test_the_summary_counts_them(tmp_path: Path) -> None:
    class V:
        name = "v"

        def predict(self, pair: Pair) -> Prediction:
            return GAPS.prediction(pair)

    er.run_eval(CFG, V(), write_labels(tmp_path / "l.csv"), load_pair, tmp_path / "run")
    summary = json.loads((tmp_path / "run" / "summary.json").read_text("utf-8"))
    assert summary["without_evidence"] == 8


def test_a_replay_keeps_only_the_gaps_its_committed_run_recorded(tmp_path: Path) -> None:
    # a replay at max_usd 0 cannot send the call that failed before; it may not add a gap
    first = stage_run(tmp_path / "a", {"s": None}, "no structured output: stop_reason=max_tokens")
    replay = stage_run(tmp_path / "b", {"s": None, "t": None}, "run budget: $0; call not sent")
    with pytest.raises(ValueError, match="never sent"):  # t: no recorded gap
        pairs_without_evidence([replay], recorded=[first])
    replay = stage_run(tmp_path / "c", {"s": None}, "run budget: $0; call not sent")
    assert pairs_without_evidence([replay], recorded=[first]) == {("i", "s")}


def test_a_recorded_gap_of_one_stage_does_not_excuse_another_stage(tmp_path: Path) -> None:
    dev = tmp_path / "dev"
    (dev / "outputs").mkdir(parents=True)
    (dev / "summary.json").write_text('{"wrong": 1, "pairs": 4}', "utf-8")
    judge_gap = stage_run(tmp_path / "j0", {"s": None}, "no structured output: max_tokens")
    diff = stage_run(tmp_path / "d", {"s": None}, "run budget: $0; call not sent")
    judge = stage_run(tmp_path / "j", {"s": None}, "run budget: $0; call not sent")
    cfg = {
        "combiner_run": str(dev),
        "evidence_runs": {"diff": str(diff), "judge": str(judge)},
        "replayed_runs": {"judge": [str(judge_gap)]},
    }
    assert load_gaps(cfg, ["judge"]).pairs == {("i", "s")}
    with pytest.raises(ValueError, match="never sent"):  # diff's replay has no recorded gap
        load_gaps(cfg, ["diff", "judge"])
