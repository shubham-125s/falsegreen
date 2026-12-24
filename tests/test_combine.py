from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
import yaml

from falsegreen.eval import compare, overlap
from falsegreen.eval import run as er
from falsegreen.eval.bootstrap import decide
from falsegreen.eval.fit_combiner import cross_fit
from falsegreen.eval.verifiers import (
    B0,
    REGISTRY,
    Pair,
    Prediction,
    StagesVerifier,
    split_signals,
    with_evidence,
)
from falsegreen.sandbox.docker import RunResult
from falsegreen.stages.base import StageContext, StageResult
from falsegreen.stages.combine import CrossFit, Logistic, choose_l2, fit, folds
from tests.test_eval_run import CFG, load_pair, write_labels


def test_fit_matches_a_hand_solved_case() -> None:
    # one balanced binary feature: standardised to -1/+1, 3 of 4 wrong at +1 and 1 of 4 at -1.
    # Stationarity: 8 * (3/4 - sigmoid(w)) = l2 * w; without a penalty w = log 3.
    rows = [{"x": float(i >= 4)} for i in range(8)]
    y = [1, 0, 0, 0, 1, 1, 1, 0]
    free = fit(rows, y, ["x"], 1e-9)
    assert free.coef["x"] == pytest.approx(math.log(3), abs=1e-6)
    assert free.intercept == pytest.approx(0, abs=1e-9)
    assert free.prob({"x": 1.0}) == pytest.approx(0.75, abs=1e-6)
    w = fit(rows, y, ["x"], 4.0).coef["x"]
    assert 8 * (0.75 - 1 / (1 + math.exp(-w))) == pytest.approx(4.0 * w, abs=1e-6)


def test_a_constant_feature_gets_no_weight_and_the_intercept_is_not_penalised() -> None:
    m = fit([{"c": 5.0}] * 10, [1] + [0] * 9, ["c"], 1e6)
    assert m.coef["c"] == 0.0
    assert m.prob({"c": 99.0}) == pytest.approx(0.1, abs=1e-6)


def test_fit_survives_perfect_separation() -> None:
    m = fit([{"x": float(i)} for i in range(6)], [0, 0, 0, 1, 1, 1], ["x"], 0.01)
    assert m.prob({"x": 0.0}) < 0.05 and m.prob({"x": 5.0}) > 0.95


def test_folds_keep_an_instance_together_and_do_not_depend_on_order() -> None:
    groups = [f"i{k // 3}" for k in range(33)]
    got = folds(groups, 5, 1)
    assert set(got) == set(groups) and sorted(set(got.values())) == [0, 1, 2, 3, 4]
    assert got == folds(groups[::-1], 5, 1) and got != folds(groups, 5, 2)


def test_choose_l2_prefers_a_strong_penalty_on_noise_and_a_weak_one_on_signal() -> None:
    groups = [f"i{k}" for k in range(40)]
    y = [k % 2 for k in range(40)]
    signal = [{"x": float(v)} for v in y]
    noise = [{"x": float((k * 7919) % 13)} for k in range(40)]
    assert choose_l2(signal, y, groups, ["x"], [0.1, 100.0], 5, 1) == 0.1
    assert choose_l2(noise, y, groups, ["x"], [0.1, 100.0], 5, 1) == 100.0


def test_cross_fit_never_trains_on_the_fold_it_scores() -> None:
    groups = [f"i{k // 2}" for k in range(40)]
    rows = [{"x": float(k % 5)} for k in range(40)]
    y = [int(k % 5 == 4) for k in range(40)]
    a = cross_fit(rows, y, groups, ["x"], [1.0, 10.0], 5, 1)
    held = a.fold_of["i0"]
    flipped = [1 - v if a.fold_of[g] == held else v for v, g in zip(y, groups, strict=True)]
    b = cross_fit(rows, flipped, groups, ["x"], [1.0, 10.0], 5, 1)
    assert a.model_for("i0") == b.model_for("i0")  # its own labels do not matter
    assert a.final != b.final
    assert a.model_for("an instance outside dev") == a.final


class FakeStage:
    def __init__(self, name: str, seconds: float) -> None:
        self.name, self.seconds = name, seconds

    def run(self, instance: object, candidate: object, context: StageContext) -> StageResult:
        return StageResult(score=0.0, features={"x": 1.0}, seconds=self.seconds, evidence=[])


def model(weight: float) -> Logistic:
    return Logistic(coef={"s.x": weight}, mean={"s.x": 0.0}, scale={"s.x": 1.0}, intercept=0, l2=1)


def test_stages_verifier_uses_the_model_that_did_not_see_the_instance() -> None:
    cf = CrossFit(final=model(0.0), folds=[model(2.0)], fold_of={"dev1": 0})
    v = StagesVerifier("v", [FakeStage("s", 7.0)], StageContext(), cf)
    p = v.predict(load_pair("dev1", "r", "a"))
    assert p.p_wrong == pytest.approx(1 / (1 + math.exp(-2.0)))
    assert p.replayed_seconds == 7.0 and p.verdict == "review"
    assert v.predict(load_pair("new", "r", "a")).p_wrong == 0.5


class FakeSandbox:
    def __init__(self) -> None:
        self.run_seconds = [100.0]

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        raise AssertionError


def test_time_spent_now_is_not_also_counted_as_replayed() -> None:
    sb = FakeSandbox()

    class Executes(FakeStage):
        def run(self, instance: object, candidate: object, context: StageContext) -> StageResult:
            sb.run_seconds.append(5.0)  # 5 of the 7 seconds ran now, 2 came from the cache
            return super().run(instance, candidate, context)

    cf = CrossFit(final=model(0.0), folds=[], fold_of={})
    v = StagesVerifier("v", [Executes("s", 7.0)], StageContext(sandbox=sb), cf)
    assert v.predict(load_pair("x", "r", "a")).replayed_seconds == pytest.approx(2.0)


class Oracle:
    name = "oracle"

    def predict(self, pair: Pair) -> Prediction:
        p = B0().predict(pair)
        wrong = {("sympy__sympy-1", "s1"), ("pytest-dev__pytest-3", "s1")}
        hit = (p.instance_id, p.submitter) in wrong
        return p.model_copy(update={"p_wrong": 0.9 if hit else 0.1})


def test_compare_gives_the_paired_difference_on_the_same_pairs(tmp_path: Path) -> None:
    labels = write_labels(tmp_path / "dev.csv")
    for name, v in (("b0", B0()), ("oracle", Oracle())):
        er.run_eval(CFG, v, labels, load_pair, tmp_path / name)
    got, own = compare.compare(tmp_path / "b0", tmp_path / "oracle", CFG, True)
    d = got["PR-AUC"]
    assert own.point == own.lo == own.hi == 1.0
    same, _ = compare.compare(tmp_path / "oracle", tmp_path / "oracle", CFG, False)
    # paired: a system minus itself is 0 in every resample
    assert same["PR-AUC"].lo == same["PR-AUC"].hi == 0.0
    assert same["PR-AUC"].level == 0.95  # an ablation
    assert d.point == pytest.approx(1 - 2 / 8)
    assert d.lo >= 0 and d.hi <= 1 and d.level == pytest.approx(1 - 0.05 / 3)
    other = tmp_path / "oracle" / "outputs" / "labels.csv"
    other.write_text(other.read_text("utf-8").replace("s3,0", "s3,1"), "utf-8")
    with pytest.raises(ValueError, match="same labelled pairs"):
        compare.compare(tmp_path / "b0", tmp_path / "oracle", CFG, True)


@pytest.mark.parametrize(
    ("d", "lo", "hi", "want"),
    [
        (0.2, 0.01, 0.4, "supported"),
        (0.2, 0.0, 0.4, "inconclusive"),
        (0.05, 0.01, 0.2, "inconclusive"),
        (0.02, 0.01, 0.09, "refuted"),
    ],
)
def test_h1_rule_as_pre_registered(d: float, lo: float, hi: float, want: str) -> None:
    assert decide(d, lo, hi, margin=0.10) == want


def test_each_hypothesis_has_one_pair_of_systems_and_its_margin() -> None:
    assert compare.hypothesis("b0", "stages12") == ("H1", 0.10)
    assert compare.hypothesis("stages12", "stages123") == ("H2", 0.05)
    assert compare.hypothesis("b1", "cascade") == ("H3", -0.05)
    assert compare.hypothesis("b0", "stages123") is None  # exploratory
    assert compare.hypothesis("stages12", "stages12_consensus") is None


def test_every_stage3_variant_is_registered_and_runs_only_its_signals() -> None:
    cfg = yaml.safe_load(Path("config/verifier_stages.yaml").read_text("utf-8"))
    run_cfg = Path(cfg["combiner_run"]) / "config.yaml"
    fitted = yaml.safe_load(run_cfg.read_text("utf-8"))["variants"]
    assert cfg["variants"] == fitted  # a verifier runs exactly what its model was fitted on
    assert set(fitted) | {"b0", "b1", "cascade", "stage5"} == set(REGISTRY)
    assert cfg.get("escalated", "stages12_judge") in fitted
    assert split_signals(["static", "suite"]) == (["static", "suite"], [])
    assert split_signals(["static", "diff.issue"]) == (["static"], ["issue"])
    assert split_signals(["suite", "diff"]) == (["suite"], ["change", "consensus", "issue"])


def test_label_files_follow_the_label_rule() -> None:
    patch = (
        "diff --git a/sympy/core/tests/test_a.py b/sympy/core/tests/test_a.py\n"
        "--- a/sympy/core/tests/test_a.py\n+++ b/sympy/core/tests/test_a.py\n"
    )
    inside = overlap.label_files(patch, "extended")
    assert inside("sympy/core/tests/test_b.py") and not inside("sympy/core/tests/sub/test_b.py")
    assert not inside("sympy/sets/tests/test_a.py")
    official = overlap.label_files(patch, "official")
    assert official("sympy/core/tests/test_a.py") and not official("sympy/core/tests/test_b.py")


def test_crossfit_round_trips_through_json() -> None:
    cf = CrossFit(final=model(0.3), folds=[model(0.1)], fold_of={"a": 0})
    assert CrossFit.model_validate(json.loads(cf.model_dump_json())) == cf


def test_log_counts_are_taken_by_the_model_so_fit_and_score_agree() -> None:
    # pre-registration, 2026-12-16: raw counts become log(1 + count), at fit and at scoring
    raw = [{"n": float(v)} for v in (0, 1, 2, 3, 8, 30, 0, 5)]
    y = [0, 0, 0, 1, 1, 1, 0, 1]
    logged = fit([{"n": math.log1p(r["n"])} for r in raw], y, ["n"], 1.0)
    m = fit(raw, y, ["n"], 1.0, log_counts=["n"])
    assert m.log_counts == ["n"]
    assert m.coef == pytest.approx(logged.coef) and m.intercept == pytest.approx(logged.intercept)
    assert m.prob({"n": 30.0}) == pytest.approx(logged.prob({"n": math.log1p(30.0)}))
    old = json.loads(model(0.3).model_dump_json())
    del old["log_counts"]  # models of M4 to M6 have no such field and keep raw counts
    assert Logistic.model_validate(old).log_counts == []


def test_cross_fit_passes_log_counts_to_every_model() -> None:
    rows = [{"n": float(i % 7)} for i in range(20)]
    y = [int(i % 7 > 3) for i in range(20)]
    cf = cross_fit(rows, y, [str(i) for i in range(20)], ["n"], [1.0, 10.0], 2, 1, ["n"])
    assert all(m.log_counts == ["n"] for m in (cf.final, *cf.folds))


def test_a_judge_that_sees_evidence_runs_after_the_stages_that_give_it() -> None:
    stage5 = {"evidence_from": "config/stages_dev.yaml"}
    assert with_evidence(["judge"], stage5) == ["static", "suite", "judge"]  # judge_cal
    assert with_evidence(["static", "suite", "judge"], stage5) == ["static", "suite", "judge"]
    assert with_evidence(["judge"], {}) == ["judge"]  # B1's judge sees no evidence
    assert with_evidence(["static", "suite"], stage5) == ["static", "suite"]
