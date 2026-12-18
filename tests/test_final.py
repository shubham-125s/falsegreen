from __future__ import annotations

import json
from collections.abc import Callable
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from assay.eval import final
from assay.eval.verifiers import REGISTRY, Pair, Prediction, Verifier
from tests.test_eval_run import CFG, LABELS, load_pair, write_labels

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


def fakes() -> dict[str, Callable[[], Verifier]]:
    names = ["b0", "b1", *[s for g in final.GROUPS.values() for s in g]]
    cost = {"b1": 0.02, "cascade": 0.005}
    return {n: partial(Fake, n, n not in ("b0", "b1", "stages12"), cost.get(n, 0.0)) for n in names}


def write_pairs(path: Path) -> Path:
    """The pair list: no label column, as the blind labelling job writes it."""
    rows = ["instance_id,repo,submitter,status", *[",".join(r[:4]) for r in LABELS]]
    path.write_text("\n".join(rows) + "\n", "utf-8")
    return path


def run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make: dict[str, Callable[[], Verifier]] | None = None,
) -> Path:
    monkeypatch.setattr(final, "git_sha", lambda: "abc")
    monkeypatch.setattr(final, "uncommitted", lambda runs: [])
    labels = write_labels(tmp_path / "labels.csv")
    pairs = write_pairs(tmp_path / "pairs.csv")
    return final.run_final(
        dict(CFG),
        make or fakes(),
        load_pair,
        [],
        labels,
        pairs,
        tmp_path / "runs",
    )


def test_scores_every_system_and_decides_the_hypotheses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = run(tmp_path, monkeypatch)
    summary = json.loads((out / "summary.json").read_text("utf-8"))
    # stages12 is as blind as b0 and stages123 perfect: H1 cannot hold; H3 at a quarter of B1's cost
    assert summary["h1"] == "refuted"
    assert summary["h2"] == "supported"  # stages123 flags both wrong patches, stages12 neither
    assert summary["h3"] == "supported"
    assert summary["comparisons"]["b1"]["cost_share"] == pytest.approx(0.25)
    assert {k: summary[k] for k in ("instances", "pairs", "wrong")} == {
        "instances": 4, "pairs": 8, "wrong": 2,
    }  # fmt: skip
    assert set(summary) == {"h1", "h2", "h3", "instances", "pairs", "wrong", "comparisons"}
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
        final.run_final(dict(CFG), {}, load_pair, [], tmp_path / "x.csv", root=tmp_path / "runs")
    assert not (tmp_path / "runs").exists()


def test_refuses_runs_that_are_not_committed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(final, "git_sha", lambda: "abc")
    monkeypatch.setattr(final, "uncommitted", lambda runs: [r for r in runs if "new" in r])
    with pytest.raises(SystemExit, match="runs/new"):
        final.run_final(dict(CFG), {}, load_pair, ["runs/old", "runs/new"], root=tmp_path / "runs")
    assert not (tmp_path / "runs").exists()


def test_a_crash_while_scoring_leaves_no_final_run_and_reads_no_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken:
        name = "cascade"

        def predict(self, pair: Pair) -> Prediction:
            raise RuntimeError("an evidence run is unfinished")

    read: list[Path] = []

    def spy(p: Path) -> list[object]:
        read.append(p)
        return []

    monkeypatch.setattr(final, "labelled_rows", spy)
    with pytest.raises(RuntimeError, match="unfinished"):
        run(tmp_path, monkeypatch, {**fakes(), "cascade": Broken})
    assert not read
    assert not (tmp_path / "runs").exists()  # the test split is not used up: run again later


def test_every_system_is_a_registered_verifier_or_model() -> None:
    made = final.systems(Path("config/verifier_stages.yaml"))
    assert {"b0", "b1", *[s for g in final.GROUPS.values() for s in g]} <= set(made)
    assert set(made) <= set(REGISTRY)  # same names as the dev evals
    cfg = yaml.safe_load(Path("config/verifier_stages.yaml").read_text("utf-8"))
    assert set(final.STAGE_VARIANTS) <= set(cfg["variants"])  # each has a fitted model


def test_the_final_config_keeps_the_dev_metric_settings() -> None:
    def load(name: str) -> dict[str, Any]:
        cfg: dict[str, Any] = yaml.safe_load(Path(f"config/{name}.yaml").read_text("utf-8"))
        return cfg

    final_cfg, dev = load("final"), load("eval_dev_all")
    assert final_cfg.pop("models") == "config/verifier_test.yaml"
    dev.pop("labels")  # the final run's labels are fixed in final.py
    assert final_cfg == dev


def test_a_container_run_missing_from_the_cache_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Missed(Fake):
        def __init__(self) -> None:
            super().__init__("stages12", perfect=False)
            self.context = SimpleNamespace(sandbox=SimpleNamespace(misses=1))

    with pytest.raises(SystemExit, match="stages12"):
        run(tmp_path, monkeypatch, {**fakes(), "stages12": Missed})
    assert not (tmp_path / "runs").exists()


def test_an_empty_config_is_not_a_final_run(tmp_path: Path) -> None:
    (tmp_path / "r1").mkdir()
    (tmp_path / "r1" / "config.yaml").write_text("", "utf-8")
    assert final.earlier_final(tmp_path) is None


@pytest.mark.parametrize(
    ("test", "dev"),
    [
        ("stages_test", "stages_dev_all"),
        ("diff_test", "diff_dev_all"),
        ("judge_stage5_test", "judge_stage5_all"),
        ("judge_b1_test", "judge_b1_all"),
    ],
)
def test_test_stage_configs_keep_the_settings_the_models_were_fitted_with(
    test: str, dev: str
) -> None:
    def load(name: str) -> dict[str, Any]:
        cfg: dict[str, Any] = yaml.safe_load(Path(f"config/{name}.yaml").read_text("utf-8"))
        for key in ("diff", "judge"):
            cfg.get(key, {}).pop("max_usd", None)  # test runs pay, dev replays: D-058
        return cfg

    t, d = load(test), load(dev)
    assert t.pop("labels") == "data/labels/held_out_pairs.csv"  # the pair list, never the labels
    d.pop("labels")
    if "evidence_from" in d:
        assert t.pop("evidence_from") == "config/stages_test.yaml"
        d.pop("evidence_from")
    assert t == d


def test_the_git_check_names_what_is_not_committed() -> None:
    assert final.uncommitted(["assay/__init__.py", "runs/never-made"]) == ["runs/never-made"]


def test_the_runs_the_scores_come_from_include_models_thresholds_and_replays() -> None:
    got = final.evidence(Path("config/verifier_stages.yaml"))
    cfg = yaml.safe_load(Path("config/verifier_stages.yaml").read_text("utf-8"))
    router = yaml.safe_load(Path("config/router.yaml").read_text("utf-8"))
    assert {cfg["combiner_run"], router["run"], *cfg["evidence_runs"].values()} <= set(got)
    assert set(cfg["replayed_runs"]["diff"]) <= set(got)
    assert final.uncommitted(got) == []  # the dev runs are all committed
