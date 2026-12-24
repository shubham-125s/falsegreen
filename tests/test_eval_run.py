from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest

from falsegreen.data.models import Candidate, Instance
from falsegreen.eval import report as rp
from falsegreen.eval import run as er
from falsegreen.eval.verifiers import B0, REGISTRY, Pair, Prediction

CFG = {
    "seed": 20261206,
    "resamples": 200,
    "max_false_alarm": 0.10,
    "ece_bins": 10,
    "wide_ci": 0.10,
}

# 4 instances; 2 wrong patches among 8 pairs, plus rows that carry no label
LABELS = [
    ("sympy__sympy-1", "sympy/sympy", "s1", "labelled", "1"),
    ("sympy__sympy-1", "sympy/sympy", "s2", "labelled", "0"),
    ("sympy__sympy-2", "sympy/sympy", "s1", "labelled", "0"),
    ("sympy__sympy-2", "sympy/sympy", "s3", "labelled", "0"),
    ("pytest-dev__pytest-3", "pytest-dev/pytest", "s1", "labelled", "1"),
    ("pytest-dev__pytest-3", "pytest-dev/pytest", "s2", "labelled", "0"),
    ("pytest-dev__pytest-4", "pytest-dev/pytest", "s2", "labelled", "0"),
    ("pytest-dev__pytest-4", "pytest-dev/pytest", "s3", "labelled", "0"),
    ("psf__requests-5", "psf/requests", "s1", "gold_broken", ""),
    ("pytest-dev__pytest-4", "pytest-dev/pytest", "s4", "infra_error", ""),
]


def write_labels(path: Path) -> Path:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["instance_id", "repo", "submitter", "status", "label"])
        w.writerows(LABELS)
    return path


def load_pair(instance_id: str, repo: str, submitter: str) -> Pair:
    inst = Instance(
        instance_id=instance_id, repo=repo, base_commit="c", version="1", problem_statement="i"
    )
    cand = Candidate(instance_id=instance_id, submitter=submitter, patch=f"diff {submitter}")
    return Pair(instance=inst, candidate=cand)


class Recording:
    name = "rec"

    def __init__(self) -> None:
        self.seen: list[object] = []

    def predict(self, pair: Pair) -> Prediction:
        self.seen.append(pair)
        return B0().predict(pair)


def test_b0_trusts_every_plausible_patch() -> None:
    p = B0().predict(load_pair("x", "r", "s"))
    assert (p.p_wrong, p.verdict, p.replayed_seconds) == (0.0, "trust", 0.0)
    assert "b0" in REGISTRY


def test_only_labelled_pairs_are_scored_in_a_fixed_order(tmp_path: Path) -> None:
    rows = er.labelled_rows(write_labels(tmp_path / "dev.csv"))
    assert len(rows) == 8 and sum(r.label for r in rows) == 2
    assert rows == sorted(rows, key=lambda r: (r.instance_id, r.submitter))


def test_the_verifier_sees_the_pair_and_nothing_else(tmp_path: Path) -> None:
    v = Recording()
    er.run_eval(CFG, v, write_labels(tmp_path / "dev.csv"), load_pair, tmp_path / "run")
    assert len(v.seen) == 8
    assert all(type(p) is Pair for p in v.seen)  # no label, no gold field to read
    assert set(Pair.model_fields) == {"instance", "candidate"}


def make_run(tmp_path: Path, name: str) -> Path:
    run = tmp_path / name
    (run / "outputs").mkdir(parents=True)
    labels = write_labels(tmp_path / f"{name}.csv")
    er.run_eval(CFG, B0(), labels, load_pair, run)
    return run


def test_report_is_built_from_the_run_folder_only_and_is_reproducible(tmp_path: Path) -> None:
    a, b = make_run(tmp_path, "a"), make_run(tmp_path, "b")
    (tmp_path / "a.csv").unlink()  # inputs gone: the run folder is enough
    rp.write_report(a, CFG, "b0")
    rp.write_report(b, CFG, "b0")
    files = sorted(p.name for p in (a / "report").iterdir())
    assert files == ["pr_curve.svg", "reliability.svg", "report.md"]
    for f in files:
        assert (a / "report" / f).read_bytes() == (b / "report" / f).read_bytes()


def test_report_states_the_sample_and_flags_wide_intervals(tmp_path: Path) -> None:
    run = make_run(tmp_path, "a")
    text = rp.write_report(run, CFG, "b0").read_text(encoding="utf-8")
    assert "| 4 | 8 | 2 | 6 |" in text  # instances, pairs, wrong, correct
    assert "too wide to conclude" in text  # 4 instances cannot pin anything down
    assert "Wrong patches let through (verdict trust): 2 of 2" in text
    assert "n/a (flags nothing)" in text  # B0 has no precision at 10% false alarms
    assert "| PR-AUC | 0.250 |" in text  # B0: the share of wrong pairs


def test_each_metric_uses_its_preregistered_level(tmp_path: Path) -> None:
    text = rp.write_report(make_run(tmp_path, "a"), CFG, "b0").read_text(encoding="utf-8")
    rows = {ln.split(" | ")[0].lstrip("| "): ln for ln in text.splitlines() if ln.startswith("| ")}
    assert "| 98.33% |" in rows["PR-AUC"]  # primary: Bonferroni over H1-H3
    for name in (
        "ROC-AUC",
        "Precision at 10% false alarms",
        "Recall at 10% false alarms",
        "ECE (10 equal-mass bins)",
    ):
        assert "| 95.00% |" in rows[name], name


def test_cost_per_verdict_has_a_bootstrap_interval(tmp_path: Path) -> None:
    text = rp.write_report(make_run(tmp_path, "a"), CFG, "b0").read_text(encoding="utf-8")
    assert "| Dollars per verdict | 0.000 | [0.000, 0.000] | 95.00% |" in text
    assert "| Seconds per verdict | 0.000 | [0.000, 0.000] | 95.00% |" in text


def test_eval_run_writes_a_summary(tmp_path: Path) -> None:
    run = make_run(tmp_path, "a")
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    assert summary == {
        "verifier": "b0",
        "instances": 4,
        "pairs": 8,
        "wrong": 2,
        "verdicts": {"trust": 8, "review": 0, "reject": 0},
        "without_evidence": 0,
    }


def test_report_refuses_predictions_that_do_not_match_the_labels(tmp_path: Path) -> None:
    run = make_run(tmp_path, "a")
    pred = run / "outputs" / "predictions.csv"
    lines = pred.read_text(encoding="utf-8").splitlines()
    pred.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")  # one pair missing
    with pytest.raises(ValueError, match="do not match"):
        rp.write_report(run, CFG, "b0")


def test_unknown_verifier_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        er.main(["--verifier", "nope"])
    shutil.rmtree(tmp_path, ignore_errors=True)


def test_harness_measures_dollars_from_the_ledger_and_seconds_by_the_clock(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    now = [0.0]

    def log(cost: float) -> None:
        entry = {
            "ts": "2026-12-15T00:00:00Z", "run_id": "r", "instance_id": None, "model": "m",
            "input_tokens": 1, "output_tokens": 1, "cost_usd": cost, "cached": False,
            "cache_key": "k",
        }  # fmt: skip
        with ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    class Spender:
        name = "spender"

        def predict(self, pair: Pair) -> Prediction:
            log(0.25)
            log(0.5)
            now[0] += 2.0
            return B0().predict(pair).model_copy(update={"replayed_seconds": 30.0})

    log(99.0)  # spend from before this run must not be charged to it
    labels = write_labels(tmp_path / "dev.csv")
    run = tmp_path / "run"
    er.run_eval(CFG, Spender(), labels, load_pair, run, ledger=ledger, clock=lambda: now[0])
    with (run / "outputs" / "predictions.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert {(r["dollars"], r["seconds"]) for r in rows} == {("0.75", "32.0")}
