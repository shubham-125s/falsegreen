from __future__ import annotations

from pathlib import Path

from assay.data.models import Candidate, Gold, Instance
from assay.data.pilot import CachedSandbox, label_instance, pick
from assay.sandbox.docker import RunResult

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


def test_cache_makes_reruns_free_and_keeps_reps_apart(tmp_path: Path) -> None:
    inner = FakeSandbox()
    cached = CachedSandbox(inner, tmp_path)
    a = cached.run("img", "s\n# assay rep 0\n", 5)
    cached.run("img", "s\n# assay rep 1\n", 5)
    assert cached.run("img", "s\n# assay rep 0\n", 5) == a
    assert len(inner.scripts) == 2
    # a run that never started is not cached, so the next pilot run retries it
    cached.run("img", "CAND_INFRA\n", 5)
    cached.run("img", "CAND_INFRA\n", 5)
    assert len(inner.scripts) == 4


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
