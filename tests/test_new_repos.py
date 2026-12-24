"""The six repositories added for M7: scripts and log parsing (pre-registration, 2026-12-16)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from falsegreen.data import labels as lab
from falsegreen.data.models import Instance
from falsegreen.sandbox.testlog import END, START, apply_failed, files_pattern, parse_log
from falsegreen.stages.static import is_test
from falsegreen.stages.suite import SUITES, parse_suite, setup_script, suite_script
from tests.test_stages import run_suite

NEW = [
    "django/django",
    "sphinx-doc/sphinx",
    "matplotlib/matplotlib",
    "scikit-learn/scikit-learn",
    "astropy/astropy",
    "pydata/xarray",
]
# on Windows plain "bash" can be WSL's: take the one that ships with git
GIT = Path(shutil.which("git") or "git")
BASH = shutil.which("bash")
if os.name == "nt":
    BASH = next((str(b) for d in GIT.parents if (b := d / "bin" / "bash.exe").exists()), None)
RUNTESTS = "./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1"


def inst(repo: str) -> Instance:
    return Instance(
        instance_id="o__r-1", repo=repo, base_commit="BASE", version="1", problem_statement="p"
    )


def patch_of(*files: str) -> str:
    return "".join(f"diff --git a/{f} b/{f}\n--- a/{f}\n+++ b/{f}\n" for f in files)


def eval_script(command: str, *files: str) -> str:
    checkout = f"git checkout BASE {' '.join(files)}"
    return f"{checkout}\n: '{START}'\n{command}\n: '{END}'\n{checkout}\n"


DJANGO_LOG = f"""+ : '{START}'
ASSAY_FILE tests/a/tests.py
test_ok (a.tests.T) ... ok
test_bad (a.tests.T) ... FAIL
test_err (a.tests.T) ... ERROR
test_skip (a.tests.T) ... skipped 'no db'
test_noise (a.tests.T) ... Internal Server Error: /x/
ok
FAIL: test_bad (a.tests.T)
ASSAY_FILE tests/a/test_b.py
A docstring instead of a name ... ok
+ : '{END}'
"""


def test_django_names_are_qualified_by_file() -> None:
    a, b = "tests/a/tests.py::", "tests/a/test_b.py::"
    assert parse_log("django/django", DJANGO_LOG) == {
        a + "test_ok (a.tests.T)": "PASSED",
        a + "test_bad (a.tests.T)": "FAILED",
        a + "test_bad": "FAILED",  # the harness also records the bare name
        a + "test_err (a.tests.T)": "ERROR",
        a + "test_skip (a.tests.T)": "SKIPPED",
        a + "test_noise (a.tests.T)": "PASSED",
        b + "A docstring instead of a name": "PASSED",
    }


def test_a_django_test_does_not_pass_because_the_next_file_prints_ok() -> None:
    log = "ASSAY_FILE a.py\ntest_x (a.T) ... boom\nASSAY_FILE b.py\nok\n"
    assert parse_log("django/django", log) == {}


def test_official_django_names_match_with_and_without_file_markers() -> None:
    ok, skipped = "test_ok (a.tests.T)", "test_skip (a.tests.T)"
    plain = "\n".join(ln for ln in DJANGO_LOG.splitlines() if not ln.startswith("ASSAY_FILE"))
    for log in (DJANGO_LOG, plain):
        got = parse_log("django/django", log)
        files = ["tests/a/tests.py"]
        assert lab.officially_resolved("django/django", got, [ok], [skipped], files)
        assert not lab.officially_resolved("django/django", got, [skipped], [], files)


def test_docstring_names_may_contain_the_separator() -> None:
    got = {"t.py::Uses a::b syntax": "PASSED"}
    assert lab.officially_resolved("django/django", got, ["Uses a::b syntax"], [], ["t.py"])


@pytest.mark.parametrize("repo", ["astropy/astropy", "scikit-learn/scikit-learn"])
def test_later_pytest_logs(repo: str) -> None:
    log = (
        "\x1b[32mPASSED\x1b[0m t.py::a[x y]\nFAILED t.py::b[p - q] - boom\n"
        "t.py::old PASSED\nSKIPPED [2] t.py:3: why\n"
    )
    assert parse_log(repo, log) == {
        "t.py::a[x y]": "PASSED",
        "t.py::b[p": "FAILED",
        "t.py::old": "PASSED",
    }


def test_matplotlib_button_names() -> None:
    log = "PASSED t.py::a[MouseButton.LEFT]\nPASSED t.py::a[MouseButton.RIGHT]\n"
    assert set(parse_log("matplotlib/matplotlib", log)) == {"t.py::a[1]", "t.py::a[3]"}


def test_django_also_calls_test_files_tests_py() -> None:
    script = lab.build_script(
        eval_script(f"{RUNTESTS} a.tests", "tests/a/tests.py"),
        patch_of("tests/a/tests.py"), "BASE", extended=True, repo="django/django",
    )  # fmt: skip
    assert f"grep -E '{files_pattern('django/django')}'" in script
    assert "tests)" in files_pattern("django/django")
    assert "|tests)" not in files_pattern("pydata/xarray")


def run_bash(script: str, cwd: Path) -> str:
    if not BASH:
        pytest.skip("no bash")
    done = subprocess.run([BASH], input=script.encode(), cwd=cwd, capture_output=True, timeout=60)
    return (done.stdout + done.stderr).decode().replace("\r", "")


def fake_django(root: Path) -> None:
    (root / "tests").mkdir()
    runner = root / "tests" / "runtests.py"
    runner.write_text('#!/bin/bash\necho "ran $*"\n', "utf-8", newline="\n")
    runner.chmod(0o755)


def test_the_django_script_runs_every_file_as_a_module(tmp_path: Path) -> None:
    files = ("tests/a/models.py", "tests/a/b/tests.py")
    script = lab.build_script(
        eval_script(f"{RUNTESTS} a.models a.b.tests", *files),
        patch_of(*files), "BASE", extended=True, repo="django/django",
    )  # fmt: skip
    loop = next(ln for ln in script.splitlines() if ln.startswith("for f in"))
    fake_django(tmp_path)
    out = run_bash(f'E_FILES="{" ".join(files)}"\n{loop}\n', tmp_path).splitlines()
    options = RUNTESTS.split(" ", 1)[1]
    assert out == [
        "ASSAY_FILE tests/a/models.py",
        f"ran {options} a.models",
        "ASSAY_FILE tests/a/b/tests.py",
        f"ran {options} a.b.tests",
    ]


def test_the_django_suite_command_translates_the_file(tmp_path: Path) -> None:
    fake_django(tmp_path)
    out = run_bash(f'set -- tests/a/b/tests.py\n{SUITES["django/django"][1]} "$1"\n', tmp_path)
    assert out.split()[-1] == "a.b.tests"


def test_files_the_command_leaves_out_do_not_disable_the_extended_set() -> None:
    files = ("tests/roots/x/index.rst", "tests/test_x.py")
    script = lab.build_script(
        eval_script("tox --current-env -epy39 -v -- tests/test_x.py", *files),
        patch_of(*files), "BASE", extended=True, repo="sphinx-doc/sphinx",
    )  # fmt: skip
    assert 'for f in $E_FILES; do tox --current-env -epy39 -v -- "$f"; done' in script


def test_a_command_without_the_official_files_is_an_error() -> None:
    script = eval_script("pytest -rA other.py", "tests/test_x.py")
    with pytest.raises(ValueError, match="test command"):
        lab.build_script(script, patch_of("tests/test_x.py"), "BASE", extended=True, repo="x/y")


def test_every_new_repo_has_a_suite_and_its_setup() -> None:
    for repo in NEW:
        script = suite_script(inst(repo), 300, 2)
        assert script.startswith(setup_script(repo)) and "--no-index" in script
        assert files_pattern(repo) in script
    assert "--no-use-pep517 -e ." in setup_script("scikit-learn/scikit-learn")


def test_django_suite_results_belong_to_their_file() -> None:
    f = "tests/a/tests.py"
    log = f"{START}\nASSAY_FILE_BEGIN {f}\ntest_ok (a.tests.T) ... ok\nASSAY_FILE_END {f} 0 3\n"
    assert parse_suite("django/django", log).tests == {f: {f"{f}::test_ok (a.tests.T)": "PASSED"}}


def test_djangos_own_test_tools_are_source_code() -> None:
    assert not is_test("django/test/client.py")
    assert is_test("tests/test_client/tests.py") and is_test("tests/a/models.py")
    assert is_test("sklearn/tree/tests/test_tree.py")


REVERSED = (
    "Applying patch pyproject.toml with 1 reject...\npatching file a.py\n"
    "Reversed (or previously applied) patch detected!  Assuming -R.\n"
)


def test_a_patch_that_the_fallback_reversed_did_not_apply() -> None:
    assert apply_failed(REVERSED + f": '{START}'\nPASSED t.py::a\n")
    assert apply_failed("ASSAY_APPLY_FAILED\n")
    # the same words printed by a test say nothing about the patch
    assert not apply_failed(f"Applied patch a.py cleanly.\n: '{START}'\n{REVERSED}")


def test_a_reversed_patch_is_no_regression_for_stage_2() -> None:
    f = "testing/test_a.py"
    body = f"{START}\nASSAY_FILE_BEGIN {f}\n%s {f}::x\nASSAY_FILE_END {f} 0 3\n{END}\n"
    got, _ = run_suite(body % "PASSED", body % "PASSED", REVERSED + body % "FAILED")
    assert got.features["patch_not_applied"] == 1 and got.features["new_failures"] == 0


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True, text=True)
    return done.stdout.strip()


def test_test_files_are_reset_when_the_test_patch_adds_one(tmp_path: Path) -> None:
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "test_old.py").write_text("base", "utf-8", newline="\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "core.autocrlf", "false")
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    base = git(tmp_path, "rev-parse", "HEAD")
    files = ("t/test_old.py", "t/test_new.py")
    test_patch = patch_of(files[0]) + (
        f"diff --git a/{files[1]} b/{files[1]}\nnew file mode 100644\n--- /dev/null\n"
    )
    script = eval_script(f"pytest -rA {' '.join(files)}", *files).replace("BASE", base)
    for extended in (True, False):
        for f in files:  # the candidate changed one and added the other
            (tmp_path / f).write_text("candidate", "utf-8")
        built = lab.build_script(script, test_patch, base, extended=extended, repo="x/y")
        run_bash(built.split(f": '{START}'")[0], tmp_path)
        assert (tmp_path / files[0]).read_text("utf-8") == "base"
        assert not (tmp_path / files[1]).exists()


def test_only_scikit_learn_gets_a_thread_limit() -> None:
    files = ("a/test_x.py",)
    for repo in NEW[1:]:  # django needs its own test command
        for extended in (True, False):
            script = lab.build_script(
                eval_script("pytest -rA a/test_x.py", *files),
                patch_of(*files), "BASE", extended=extended, repo=repo,
            )  # fmt: skip
            limited = "export OMP_NUM_THREADS=2\n"
            assert script.startswith(limited) is (repo == "scikit-learn/scikit-learn")
            assert (limited in setup_script(repo)) is (repo == "scikit-learn/scikit-learn")
