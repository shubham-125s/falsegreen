from __future__ import annotations

import pytest

from falsegreen.data.models import Candidate, Instance
from falsegreen.sandbox.docker import RunResult
from falsegreen.sandbox.testlog import END, START
from falsegreen.stages.base import StageContext, StageError, StageResult
from falsegreen.stages.static import StaticStage, parse_patch
from falsegreen.stages.suite import SuiteStage, image_for, parse_suite, suite_executed, suite_script

INST = Instance(
    instance_id="pytest-dev__pytest-1",
    repo="pytest-dev/pytest",
    base_commit="abc",
    version="1",
    problem_statement="`evaluate` in mark/expression.py crashes on None",
)

PATCH = """\
diff --git a/src/mark/expression.py b/src/mark/expression.py
--- a/src/mark/expression.py
+++ b/src/mark/expression.py
@@ -10,4 +10,7 @@ def evaluate(x):
     a = 1
-    assert a
--- not a header, a removed line
+    if x == "None":
+        return True
+    try:
+        pass
+    except Exception:
+++ not a header, an added line
diff --git a/src/other.py b/src/other.py
--- a/src/other.py
+++ b/src/other.py
@@ -1 +1 @@
-x = 1
+x = 2
diff --git a/testing/test_expression.py b/testing/test_expression.py
--- a/testing/test_expression.py
+++ b/testing/test_expression.py
@@ -5,2 +5,1 @@ def test_it():
     y = 1
-    assert y
diff --git a/repro.py b/repro.py
new file mode 100644
--- /dev/null
+++ b/repro.py
@@ -0,0 +1 @@
+print(1)
"""


def cand(patch: str = PATCH) -> Candidate:
    return Candidate(instance_id=INST.instance_id, submitter="s", patch=patch)


def test_patch_parser_follows_hunk_lengths() -> None:
    files = parse_patch(PATCH)
    assert [f.path for f in files] == [
        "src/mark/expression.py", "src/other.py", "testing/test_expression.py", "repro.py",
    ]  # fmt: skip
    assert len(files[0].removed) == 2 and len(files[0].added) == 6
    assert files[0].scopes == {"evaluate"}
    assert [f.new for f in files] == [False, False, False, True]


def test_static_features_match_a_hand_count() -> None:
    res = StaticStage().run(INST, cand(), StageContext())
    f = res.features
    assert f["source_files"] == 3 and f["new_files"] == 1
    assert f["existing_tests_modified"] == 1 and f["test_checks_removed"] == 1
    assert f["source_checks_removed"] == 1
    assert f["broad_except_added"] == 1 and f["literal_special_cases"] == 1
    assert f["dependency_files_touched"] == 0
    assert f["source_files_not_in_issue"] == 1  # other.py; expression.py is named
    assert res.score == pytest.approx(6 / 7)
    assert res.seconds == 0.0


def test_static_stage_survives_an_empty_or_malformed_patch() -> None:
    for patch in ("", "garbage\n", "@@ -1 +1 @@\n+x\n"):
        assert StaticStage().run(INST, cand(patch), StageContext()).score == 0.0


def suite_log(files: dict[str, tuple[int, str]], end: bool = True) -> str:
    parts = [START]
    for path, (rc, body) in files.items():
        parts += [f"ASSAY_FILE_BEGIN {path}", body, f"ASSAY_FILE_END {path} {rc} 3"]
    return "\n".join(parts + ([END] if end else [])) + "\n"


class FakeSandbox:
    """Answers base runs, the patched run and the confirmation run, in that order."""

    def __init__(self, *logs: str, timed_out: bool = False) -> None:
        self.logs, self.calls, self.timed_out = list(logs), [], timed_out  # type: ignore[var-annotated]

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        self.calls.append((image, script))
        return RunResult(log=self.logs.pop(0), exit_code=0, timed_out=self.timed_out, seconds=10.0)


A, B = "testing/test_a.py", "testing/test_b.py"
OK = suite_log({A: (0, f"PASSED {A}::x\nPASSED {A}::y"), B: (0, f"PASSED {B}::z")})


def run_suite(*logs: str) -> tuple[StageResult, FakeSandbox]:
    sb = FakeSandbox(*logs)
    return SuiteStage(900, 60).run(INST, cand(), StageContext(sandbox=sb)), sb


def test_suite_with_no_new_failure_scores_zero_and_needs_no_confirmation() -> None:
    res, sb = run_suite(OK, OK, OK)
    assert res.score == 0.0 and res.evidence == [] and res.seconds == 30.0
    assert len(sb.calls) == 3
    assert sb.calls[0][1] != sb.calls[1][1]  # base repetitions are separate cache entries
    assert "ASSAY_PATCH_" not in sb.calls[0][1] and "ASSAY_PATCH_" in sb.calls[2][1]


def test_suite_reports_a_confirmed_new_failure_and_a_missing_test() -> None:
    broken = suite_log({A: (1, f"FAILED {A}::x - boom"), B: (0, f"PASSED {B}::z")})
    again = suite_log({A: (1, f"FAILED {A}::x - boom")})
    res, sb = run_suite(OK, OK, broken, again)
    assert res.score == 1.0
    assert res.evidence == [f"newly failing: {A}::x", f"newly failing: {A}::y"]
    assert res.features["files_with_new_failures"] == 1
    assert A in sb.calls[3][1] and B not in sb.calls[3][1]  # only the failing file again


def test_suite_drops_failures_that_do_not_repeat() -> None:
    once = suite_log({A: (1, f"FAILED {A}::x\nPASSED {A}::y"), B: (0, f"PASSED {B}::z")})
    res, _ = run_suite(OK, OK, once, suite_log({A: (0, f"PASSED {A}::x\nPASSED {A}::y")}))
    assert res.score == 0.0


def test_suite_ignores_tests_that_are_flaky_or_failing_at_base() -> None:
    flaky = suite_log({A: (1, f"FAILED {A}::x\nPASSED {A}::y"), B: (0, f"PASSED {B}::z")})
    res, _ = run_suite(OK, flaky, flaky)
    assert res.score == 0.0


def test_a_file_that_times_out_is_lost_not_failed() -> None:
    lost = suite_log({A: (124, f"FAILED {A}::x"), B: (0, f"PASSED {B}::z")})
    res, _ = run_suite(OK, OK, lost)
    assert res.score == 0.0 and res.features["files_lost"] == 1
    assert res.features["share_of_files_compared"] == 0.5


def run_with_retry(*logs: str) -> tuple[StageResult, FakeSandbox]:
    sb = FakeSandbox(*logs)
    stage = SuiteStage(900, 60, retry_timeout_s=400)
    return stage.run(INST, cand(), StageContext(sandbox=sb)), sb


LOST_A = suite_log({A: (124, ""), B: (0, f"PASSED {B}::z")})
A_PASSES = suite_log({A: (0, f"PASSED {A}::x\nPASSED {A}::y")})
A_FAILS = suite_log({A: (1, f"FAILED {A}::x\nPASSED {A}::y")})


A_FAILS_B_OK = suite_log({A: (1, f"FAILED {A}::x\nPASSED {A}::y"), B: (0, f"PASSED {B}::z")})


def test_a_file_lost_everywhere_is_retried_alone_with_the_longer_limit() -> None:
    res, sb = run_with_retry(LOST_A, A_PASSES, LOST_A, A_PASSES, LOST_A, A_FAILS, A_FAILS)
    assert res.score == 1.0 and res.evidence == [f"newly failing: {A}::x"]
    assert res.features["files_lost"] == 0 and res.features["share_of_files_compared"] == 1.0
    retries = [s for _, s in sb.calls if "timeout -k 5 400" in s]
    assert len(retries) == 3 and all(f"{A}\nASSAY_FILES" in s and B not in s for s in retries)
    assert len(set(sb.calls[:4])) == 4  # each base repetition is its own cache entry


def test_a_confirmation_run_that_times_out_is_retried_too() -> None:
    res, _ = run_with_retry(OK, OK, A_FAILS, suite_log({A: (124, "")}), A_FAILS)
    assert f"newly failing: {A}::x" in res.evidence


def test_a_failure_that_cannot_be_confirmed_is_reported() -> None:
    still = suite_log({A: (124, "")})
    res, _ = run_with_retry(OK, OK, A_FAILS_B_OK, still, still)
    assert res.score == 0.0
    assert res.evidence == [f"new failure, but no result when run again: {A}"]


def test_files_that_never_started_are_reported() -> None:
    only_b = suite_log({B: (0, f"PASSED {B}::z")}, end=False)
    sb = FakeSandbox(OK, OK, only_b, timed_out=True)
    res = SuiteStage(900, 60).run(INST, cand(), StageContext(sandbox=sb))
    assert res.features["files_lost"] == 1
    assert f"no result with the patch: {A}" in res.evidence
    assert "a base run hit the overall time limit" in res.evidence


def test_a_file_without_a_base_result_is_reported() -> None:
    still = suite_log({A: (124, "")})
    res, _ = run_with_retry(LOST_A, still, LOST_A, still, LOST_A, still)
    assert res.evidence == [f"no result at the base commit: {A}"]


def test_a_patch_that_does_not_apply_is_suspicious() -> None:
    res, _ = run_suite(OK, OK, "ASSAY_APPLY_FAILED\n")
    assert res.score == 1.0 and res.features["patch_not_applied"] == 1


def test_infrastructure_failures_raise_and_are_not_cached() -> None:
    with pytest.raises(StageError):
        run_suite("docker: no such image\n")
    with pytest.raises(StageError):
        SuiteStage(900, 60).run(INST, cand(), StageContext())
    cut = RunResult(log=suite_log({}, end=False), exit_code=137, timed_out=False, seconds=1.0)
    assert not suite_executed(cut)
    assert suite_executed(cut.model_copy(update={"timed_out": True}))


def test_sympy_files_are_parsed_one_by_one() -> None:
    f = "sympy/core/tests/test_x.py"
    run = parse_suite("sympy/sympy", suite_log({f: (1, f"{f}[2]\ntest_a ok\ntest_b F")}))
    assert run.tests[f] == {f"{f}::test_a": "PASSED", f"{f}::test_b": "FAILED"}
    assert run.file_seconds == {f: 3}


def test_script_resets_tests_to_base_and_image_follows_from_the_id() -> None:
    script = suite_script(INST, 60, 2)
    assert "git ls-tree -r --name-only abc -- testing/" in script
    assert script.index("git checkout abc") < script.index(START)
    assert image_for("pytest-dev__pytest-1") == (
        "swebench/sweb.eval.x86_64.pytest-dev_1776_pytest-1:latest"
    )


def test_results_of_pytest_sessions_inside_a_test_are_not_counted() -> None:
    # pytest's own tests run small sessions whose output looks like real results
    body = f"PASSED {A}::x\nPASSED test_inner.py::ok\nFAILED test_inner.py::bad\nERROR: usage"
    run = parse_suite("pytest-dev/pytest", suite_log({A: (0, body)}))
    assert run.tests[A] == {f"{A}::x": "PASSED"}
