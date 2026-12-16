from __future__ import annotations

import json
from pathlib import Path

from assay.data.models import Candidate, Instance
from assay.eval.run import LabelRow
from assay.eval.stage_run import run_stages, schedule
from assay.eval.verifiers import Pair
from assay.stages.base import StageContext, StageError, StageResult


def row(iid: str, repo: str, sub: str) -> LabelRow:
    return LabelRow(instance_id=iid, repo=repo, submitter=sub, label=1)


def load(iid: str, repo: str, sub: str) -> Pair:
    inst = Instance(instance_id=iid, repo=repo, base_commit="c", version="1", problem_statement="i")
    return Pair(instance=inst, candidate=Candidate(instance_id=iid, submitter=sub, patch="p"))


class Fake:
    name = "fake"

    def run(self, instance: Instance, candidate: Candidate, context: StageContext) -> StageResult:
        if candidate.submitter == "down":
            raise StageError("no evidence")
        return StageResult(score=0.5, features={"f": 1.0}, seconds=2.0, evidence=[])


def test_slow_repo_first_and_instances_take_turns() -> None:
    rows = [
        row("p-1", "pytest-dev/pytest", "a"),
        row("s-1", "sympy/sympy", "a"),
        row("s-1", "sympy/sympy", "b"),
        row("s-2", "sympy/sympy", "a"),
    ]
    assert [(k[0], k[2]) for k in schedule(rows)] == [
        ("s-1", "a"), ("s-2", "a"), ("s-1", "b"), ("p-1", "a"),
    ]  # fmt: skip


def test_every_pair_gets_a_line_without_a_label_and_failures_are_kept(tmp_path: Path) -> None:
    pairs = [("s-2", "r", "a"), ("s-1", "r", "down"), ("s-1", "r", "a")]
    out = tmp_path / "stages.jsonl"
    counts = run_stages(pairs, load, [Fake()], StageContext(), 2, out)
    got = [json.loads(ln) for ln in out.read_text("utf-8").splitlines()]
    assert counts == {"ok": 2, "no_evidence": 1}
    assert [(g["instance_id"], g["submitter"]) for g in got] == [
        ("s-1", "a"), ("s-1", "down"), ("s-2", "a"),
    ]  # fmt: skip
    assert got[0]["stages"]["fake"]["score"] == 0.5
    assert got[1]["stages"] is None and "no evidence" in got[1]["reason"]
    assert all("label" not in g for g in got)
