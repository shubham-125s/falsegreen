from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from falsegreen.data.swebench import load_candidates, load_gold, load_instances, load_outcomes

ROW = {
    "instance_id": "psf__requests-1",
    "repo": "psf/requests",
    "base_commit": "abc",
    "version": "2.0",
    "problem_statement": "It breaks.",
    "hints_text": "a later comment",
    "patch": "GOLD PATCH",
    "test_patch": "GOLD TESTS",
    "FAIL_TO_PASS": ["t::a"],
    "PASS_TO_PASS": ["t::b", "t::c"],
    "image": "swebench/sweb.eval.x86_64.psf_1776_requests-1:latest",
    "eval_script": "pytest t.py",
}


@pytest.fixture
def parquet(tmp_path: Path) -> Path:
    path = tmp_path / "verified.parquet"
    pq.write_table(pa.Table.from_pylist([ROW]), path)
    return path


def test_instance_carries_no_gold_data(parquet: Path) -> None:
    [inst] = load_instances(parquet)
    assert inst.instance_id == "psf__requests-1"
    assert inst.problem_statement == "It breaks."
    dumped = json.dumps(inst.model_dump())
    for leak in ("GOLD", "t::a", "eval_script", "later comment"):
        assert leak not in dumped


def test_gold_is_keyed_by_instance(parquet: Path) -> None:
    gold = load_gold(parquet)["psf__requests-1"]
    assert gold.patch == "GOLD PATCH"
    assert gold.fail_to_pass == ["t::a"]
    assert gold.pass_to_pass == ["t::b", "t::c"]


def test_candidates_read_from_submission_logs(tmp_path: Path) -> None:
    for iid in ("a__b-1", "a__b-2"):
        (tmp_path / iid).mkdir()
        (tmp_path / iid / "patch.diff").write_text(f"diff for {iid}")
    (tmp_path / "a__b-3").mkdir()  # no patch.diff: no candidate
    cands = load_candidates(tmp_path, submitter="sub")
    assert [(c.instance_id, c.submitter, c.patch) for c in cands] == [
        ("a__b-1", "sub", "diff for a__b-1"),
        ("a__b-2", "sub", "diff for a__b-2"),
    ]


def test_outcomes_follow_results_json(tmp_path: Path) -> None:
    results = tmp_path / "results.json"
    results.write_text(json.dumps({"resolved": ["x-1"], "no_generation": ["x-3"], "no_logs": []}))
    outcomes = load_outcomes(results, submitter="sub", instance_ids=["x-1", "x-2", "x-3"])
    # x-3 produced no patch, so it has no outcome
    assert [(o.instance_id, o.resolved) for o in outcomes] == [("x-1", True), ("x-2", False)]
