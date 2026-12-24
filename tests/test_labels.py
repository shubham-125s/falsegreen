from __future__ import annotations

from falsegreen.data import labels as lab
from falsegreen.data.models import Candidate

TEST_PATCH = (
    "diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py\n--- a/pkg/tests/test_a.py\n"
    "+++ b/pkg/tests/test_a.py\n@@ -1 +1 @@\n-x\n+y\n"
    "diff --git a/test_root.py b/test_root.py\n--- a/test_root.py\n+++ b/test_root.py\n"
)
SCRIPT = """#!/bin/bash
set -uxo pipefail
cd /testbed
python -m pip install -e .
git checkout BASE pkg/tests/test_a.py test_root.py
git apply -v - <<'EOF_1'
<patch>
EOF_1
: '>>>>> Start Test Output'
pytest -rA pkg/tests/test_a.py test_root.py
: '>>>>> End Test Output'
git checkout BASE pkg/tests/test_a.py test_root.py
"""


def test_official_files_come_from_test_patch_in_order() -> None:
    assert lab.official_files(TEST_PATCH) == ["pkg/tests/test_a.py", "test_root.py"]


def test_extended_script_swaps_file_list_and_goes_offline() -> None:
    s = lab.build_script(SCRIPT, TEST_PATCH, "BASE", extended=True)
    assert "git ls-tree --name-only BASE -- pkg/tests/" in s
    assert "git ls-tree --name-only BASE |" in s  # repo root, for test_root.py
    # one process per file: no cross-file interference, an unimportable file affects only itself
    assert 'for f in $E_FILES; do pytest -rA "$f"; done' in s
    assert "git checkout BASE $E_FILES" in s
    assert "pip install --no-index --no-build-isolation --no-deps -e ." in s
    assert s.index("E_FILES=") < s.index("git checkout BASE $E_FILES")


def test_official_script_keeps_file_list_but_goes_offline() -> None:
    s = lab.build_script(SCRIPT, TEST_PATCH, "BASE", extended=False)
    assert "pytest -rA pkg/tests/test_a.py test_root.py" in s
    assert "E_FILES" not in s
    assert "--no-index" in s


PYTEST_LOG = """noise PASSED before
: '>>>>> Start Test Output'
PASSED t.py::test_ok
FAILED t.py::test_bad - AssertionError: boom
SKIPPED [1] t.py:9: no network
PASSED t.py::test_p[/tmp/abc/x.txt]
: '>>>>> End Test Output'
PASSED after.py::ignored
"""


def test_pytest_parser_reads_only_the_marked_block() -> None:
    assert lab.parse_log("pytest-dev/pytest", PYTEST_LOG) == {
        "t.py::test_ok": "PASSED",
        "t.py::test_bad": "FAILED",
        "t.py::test_p[/tmp/abc/x.txt]": "PASSED",
    }


def test_log_without_markers_is_parsed_whole() -> None:
    assert lab.parse_log("pytest-dev/pytest", "PASSED t.py::a\nFAILED t.py::b - x\n") == {
        "t.py::a": "PASSED",
        "t.py::b": "FAILED",
    }


def test_pytest_options_parser_trims_tmp_paths_like_the_harness() -> None:
    got = lab.parse_log("psf/requests", PYTEST_LOG)
    assert got["t.py::test_p[/x.txt]"] == "PASSED"


SYMPY_LOG = """: '>>>>> Start Test Output'
sympy/a/tests/test_x.py[2]
test_one ok
test_two F
sympy/a/tests/test_y.py[2]
test_one E
test_three ok
________________________________ sympy/a/tests/test_y.py:test_four ________________________________
: '>>>>> End Test Output'
"""


def test_sympy_parser_qualifies_names_by_file() -> None:
    assert lab.parse_log("sympy/sympy", SYMPY_LOG) == {
        "sympy/a/tests/test_x.py::test_one": "PASSED",
        "sympy/a/tests/test_x.py::test_two": "FAILED",
        "sympy/a/tests/test_y.py::test_one": "ERROR",
        "sympy/a/tests/test_y.py::test_three": "PASSED",
        "sympy/a/tests/test_y.py::test_four": "FAILED",
    }


def test_official_check_matches_bare_sympy_names() -> None:
    status = lab.parse_log("sympy/sympy", SYMPY_LOG)
    assert lab.officially_resolved("sympy/sympy", status, ["test_three"], []) is True
    assert lab.officially_resolved("sympy/sympy", status, ["test_two"], []) is False


def test_official_check_follows_harness_rules() -> None:
    status = {"a": "PASSED", "b": "SKIPPED", "c": "FAILED"}
    assert lab.officially_resolved("psf/requests", status, ["a"], ["b"]) is True
    assert lab.officially_resolved("psf/requests", status, ["b"], []) is False  # F2P skip fails
    assert lab.officially_resolved("psf/requests", status, ["a"], ["missing"]) is False


def test_label_needs_a_stable_gold_pass_and_a_stable_candidate_failure() -> None:
    gold = [{"a": "PASSED", "b": "PASSED", "f": "PASSED"}, {"a": "PASSED", "b": "PASSED"}]
    # f is flaky under gold -> excluded; b fails once only -> not counted; a fails twice
    cand = [{"a": "FAILED", "b": "FAILED", "f": "FAILED"}, {"a": "ERROR", "b": "PASSED"}]
    assert lab.label(gold, cand) == (1, ["a"])
    assert lab.label(gold, [{"a": "PASSED", "b": "SKIPPED"}] * 2) == (0, [])
    # a missing test (file failed to import) counts as failed
    assert lab.label(gold, [{"b": "PASSED"}] * 2) == (1, ["a"])


def test_dedupe_merges_cosmetic_differences_and_samples_deterministically() -> None:
    def c(sub: str, patch: str) -> Candidate:
        return Candidate(instance_id="i", submitter=sub, patch=patch)

    cands = [
        c("e2", "\ndiff --git a/x b/x\nindex 111..222 100644\n+y  \n"),
        c("e1", "diff --git a/x b/x\nindex 333..444 100644\n+y\n"),
        c("e3", "diff --git a/x b/x\n+z\n"),
    ]
    groups = lab.dedupe(cands)
    # one group per distinct patch, represented by its alphabetically first entry
    assert [(g.submitter, n) for g, n in groups] == [("e1", 2), ("e3", 1)]
    assert groups[0][0].patch == cands[1].patch  # the representative's patch, byte for byte
    assert lab.sample(groups, k=1, seed=5) == lab.sample(groups, k=1, seed=5)
    assert len(lab.sample(groups, k=5, seed=5)) == 2


def test_sympy_parser_keeps_skips_and_xfails_apart_from_failures() -> None:
    log = "sympy/a/tests/test_x.py[3] \ntest_s s\ntest_f f\ntest_X X\n"
    assert lab.parse_log("sympy/sympy", log) == {
        "sympy/a/tests/test_x.py::test_s": "SKIPPED",
        "sympy/a/tests/test_x.py::test_f": "XFAIL",
        "sympy/a/tests/test_x.py::test_X": "PASSED",
    }


def test_truncated_dataset_names_match_like_in_the_harness() -> None:
    def ok(status: dict[str, str], name: str) -> bool:
        return lab.officially_resolved("astropy/astropy", status, [name], [])

    assert ok({"t.py::a[ceci n'est]": "PASSED"}, "t.py::a[ceci")
    assert ok({"t.py::a[x 1]": "PASSED", "t.py::a[x 2]": "XFAIL"}, "t.py::a[x")
    assert not ok({"t.py::a[x 1]": "PASSED", "t.py::a[x 2]": "FAILED"}, "t.py::a[x")  # ambiguous
    assert not ok({"t.py::a[x]y": "PASSED"}, "t.py::a[x]")  # only unclosed names
    assert not ok({"t.py::ab": "PASSED"}, "t.py::a")
