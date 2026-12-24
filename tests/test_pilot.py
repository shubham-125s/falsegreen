from __future__ import annotations

from pathlib import Path

import pytest

from falsegreen.data import pilot
from falsegreen.data.models import Candidate, Gold, Instance
from falsegreen.data.pilot import label_instance, pick
from falsegreen.eval.run import pair_rows
from falsegreen.sandbox.docker import RunResult

INST = Instance(
    instance_id="o__r-1",
    repo="pytest-dev/pytest",
    base_commit="BASE",
    version="1",
    problem_statement="p",
)
TEST_PATCH = "diff --git a/t/test_a.py b/t/test_a.py\n"
GOLD = Gold(
    instance_id="o__r-1",
    patch="GOLDFIX",
    test_patch=TEST_PATCH,
    fail_to_pass=["t/test_a.py::f2p"],
    pass_to_pass=["t/test_a.py::p2p"],
    image="img",
    eval_script=(
        "git checkout BASE t/test_a.py\n: '>>>>> Start Test Output'\npytest -rA t/test_a.py\n"
        ": '>>>>> End Test Output'\n"
    ),
)
BASE_OK = "PASSED t/test_a.py::f2p\nPASSED t/test_a.py::p2p\n"


class FakeSandbox:
    """Gold passes everything; CAND_WRONG breaks a neighbouring test; CAND_SLOW times out;
    CAND_INFRA never starts (a stuck or failed container: no output at all)."""

    def __init__(self) -> None:
        self.scripts: list[str] = []

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        self.scripts.append(script)
        if "CAND_INFRA" in script:
            return RunResult(log="", exit_code=125, timed_out=False, seconds=1.0)
        body = BASE_OK + "PASSED t/test_b.py::other\n"
        if "CAND_WRONG" in script:
            body = BASE_OK + "FAILED t/test_b.py::other - boom\n"
        log = f": '>>>>> Start Test Output'\n{body}: '>>>>> End Test Output'\n"
        return RunResult(log=log, exit_code=0, timed_out="CAND_SLOW" in script, seconds=1.0)


def _cand(sub: str, patch: str) -> tuple[Candidate, int]:
    return Candidate(instance_id="o__r-1", submitter=sub, patch=patch), 1


def test_label_instance_end_to_end() -> None:
    sb = FakeSandbox()
    cands = [
        _cand("e1", "CAND_OK"),
        _cand("e2", "CAND_WRONG"),
        _cand("e3", "CAND_SLOW"),
        _cand("e4", "CAND_INFRA"),
    ]
    rows = label_instance(INST, GOLD, cands, sb, reps=2, timeout_s=10)
    got = {r.submitter: (r.status, r.label, r.broken, r.official_agree) for r in rows}
    assert got == {
        "e1": ("labelled", 0, [], True),
        "e2": ("labelled", 1, ["t/test_b.py::other"], True),
        "e3": ("timeout", None, [], None),
        # a run that never started is no evidence: no label (not "all tests missing" = wrong)
        "e4": ("infra_error", None, [], None),
    }
    assert all(r.e_mode == "extended" for r in rows)
    assert sum("GOLDFIX" in s for s in sb.scripts) == 2  # gold run once per rep, shared


def test_broken_gold_environment_labels_nothing() -> None:
    class BrokenGold(FakeSandbox):
        def run(self, image: str, script: str, timeout_s: int) -> RunResult:
            log = (
                ": '>>>>> Start Test Output'\nFAILED t/test_a.py::f2p\n: '>>>>> End Test Output'\n"
            )
            return RunResult(log=log, exit_code=1, timed_out=False, seconds=1.0)

    rows = label_instance(INST, GOLD, [_cand("e1", "CAND_OK")], BrokenGold(), reps=2, timeout_s=9)
    assert [(r.status, r.label) for r in rows] == [("gold_broken", None)]


def test_gold_run_that_never_started_labels_nothing() -> None:
    class NoGold(FakeSandbox):
        def run(self, image: str, script: str, timeout_s: int) -> RunResult:
            return RunResult(log="", exit_code=125, timed_out=False, seconds=1.0)

    rows = label_instance(INST, GOLD, [_cand("e1", "CAND_OK")], NoGold(), reps=2, timeout_s=9)
    assert [(r.status, r.label) for r in rows] == [("infra_error", None)]


def test_pick_is_stratified_and_seeded() -> None:
    by_repo = {
        "a": [f"a{i}" for i in range(38)],
        "b": [f"b{i}" for i in range(10)],
        "c": [f"c{i}" for i in range(5)],
        "d": [f"d{i}" for i in range(4)],
    }
    got = pick(by_repo, 10, seed=1)
    assert len(got) == 10 and got == pick(by_repo, 10, seed=1)
    assert [sum(x.startswith(r) for x in got) for r in "abcd"] == [6, 2, 1, 1]


def test_run_cut_short_is_no_evidence() -> None:
    # an OOM kill inside the container leaves tests missing; missing must not read as "wrong"
    class Cut(FakeSandbox):
        def run(self, image: str, script: str, timeout_s: int) -> RunResult:
            res = super().run(image, script, timeout_s)
            if "CAND_OOM" in script:
                killed = "bash: line 12:   345 Killed                  pytest -rA t/test_a.py\n"
                return res.model_copy(update={"log": killed + res.log})
            if "CAND_DIED" in script:  # container gone before the end marker
                return res.model_copy(update={"log": res.log.split("PASSED")[0]})
            return res

    cands = [_cand("e1", "CAND_OOM"), _cand("e2", "CAND_DIED")]
    rows = label_instance(INST, GOLD, cands, Cut(), reps=2, timeout_s=10)
    assert [(r.status, r.label) for r in rows] == [("infra_error", None)] * 2


def test_gold_timeout_on_e_falls_back_to_the_official_files() -> None:
    class SlowE(FakeSandbox):
        def run(self, image: str, script: str, timeout_s: int) -> RunResult:
            res = super().run(image, script, timeout_s)
            slow = "GOLDFIX" in script and "$E_FILES" in script
            return res.model_copy(update={"timed_out": slow}) if slow else res

    rows = label_instance(INST, GOLD, [_cand("e1", "CAND_OK")], SlowE(), reps=2, timeout_s=10)
    assert [(r.e_mode, r.status, r.label) for r in rows] == [("official", "labelled", 0)]


def test_named_instances_are_labelled_alone_and_must_be_dev_with_a_candidate() -> None:
    by_repo = {"a/a": ["a-1", "a-2"], "b/b": ["b-1"]}
    assert pilot.instance_ids(by_repo, {"instances": ["b-1", "a-2"], "seed": 1}) == ["a-2", "b-1"]
    assert pilot.instance_ids(by_repo, {"seed": 1}) == ["a-1", "a-2", "b-1"]  # all of them
    with pytest.raises(ValueError, match="x-9"):
        pilot.instance_ids(by_repo, {"instances": ["x-9"], "seed": 1})


def test_a_blind_summary_counts_statuses_and_hides_every_label() -> None:
    def row(status: str, label: int | None) -> pilot.Row:
        return pilot.Row(
            instance_id="i", repo="r", submitter="s", group_size=1, e_mode="extended",
            status=status, label=label, broken=[], official_agree=False, seconds=1.0,
        )  # fmt: skip

    rows = [row("labelled", 0), row("labelled", 1), row("gold_broken", None)]
    assert pilot.status_counts(rows, blind=False) == {
        "gold_broken": 1, "labelled:0": 1, "labelled:1": 1,
    }  # fmt: skip
    blind = pilot.status_counts(rows, blind=True)
    assert blind == {"gold_broken": 1, "labelled": 2}  # pre-registration, 2026-12-16


def test_only_a_summary_that_is_not_blind_counts_disagreements() -> None:
    rows = [
        pilot.Row(
            instance_id="i", repo="r", submitter="s", group_size=1, e_mode="extended",
            status="labelled", label=1, broken=[], official_agree=False, seconds=1.0,
        )
    ]  # fmt: skip
    assert pilot.label_only_extras(rows, blind=False) == {"official_disagreements": 1}
    assert pilot.label_only_extras(rows, blind=True) == {}


def test_the_dev_job_refuses_to_write_the_held_out_table(tmp_path: Path) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text("output: held_out\n", "utf-8")
    with pytest.raises(ValueError, match="held-out"):
        pilot.main(cfg)


def test_the_pair_list_has_no_label_and_gives_the_stage_runners_their_pairs(
    tmp_path: Path,
) -> None:
    def row(sub: str, status: str, label: int | None) -> pilot.Row:
        return pilot.Row(
            instance_id="i", repo="r", submitter=sub, group_size=1, e_mode="extended",
            status=status, label=label, broken=["t"], official_agree=False, seconds=1.0,
        )  # fmt: skip

    rows = [row("b", "labelled", 1), row("a", "labelled", 0), row("c", "timeout", None)]
    path = pilot.write_pairs(rows, tmp_path / "pairs.csv")
    assert path.read_text("utf-8").splitlines()[0] == "instance_id,repo,submitter,status"
    assert [r.submitter for r in pair_rows(path)] == ["a", "b"]  # labelled only, sorted
