"""Stage 2: run the repo's own test suite, as it is at the base commit, on base and on the patch.

Only public information is used: the base commit, the image named after the instance, and one
fixed test command per repo. The stage does not know which tests the benchmark uses.

Each test file runs in its own process (D-016) with its own time limit, two at a time, and its
output is written in one piece when it ends, so a run that hits the overall limit still tells
what happened in every file that finished.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from falsegreen.data.models import Candidate, Instance
from falsegreen.sandbox.docker import RunResult, with_patch
from falsegreen.sandbox.testlog import (
    DJANGO_FILE,
    END,
    PIP_OFFLINE,
    START,
    apply_failed,
    by_module,
    environment,
    files_pattern,
    parse_log,
)
from falsegreen.stages.base import StageContext, StageError, StageResult

# repo -> (folder holding its tests, test command)
SUITES = {
    "sympy/sympy": (
        "sympy/",
        "env PYTHONWARNINGS=ignore::UserWarning,ignore::SyntaxWarning bin/test --verbose",
    ),
    "pytest-dev/pytest": ("testing/", "pytest -rA"),
    "pylint-dev/pylint": ("tests/", "pytest -rA"),
    "psf/requests": (".", "pytest -rA"),
    "django/django": (
        "tests/",
        "env LC_ALL=C.UTF-8 "
        + by_module("./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1"),
    ),
    "sphinx-doc/sphinx": ("tests/", "python -m pytest -rA"),
    "matplotlib/matplotlib": ("lib/", "pytest -rA"),
    "scikit-learn/scikit-learn": ("sklearn/", "pytest -rA"),
    # its oldest pytest has no -rA for passed tests: their status is read from the progress lines
    "astropy/astropy": (
        "astropy/",
        "pytest -rA -vv -o console_output_style=classic --tb=no",
    ),
    "pydata/xarray": ("xarray/", "pytest -rA"),
}
_FILE = re.compile(r"^ASSAY_FILE_END (\S+) (\d+) (\d+)$")
_BEGIN = "ASSAY_FILE_BEGIN "
SETUP = (  # part of the cache key: any edit discards every cached stage 2 run
    "source /opt/miniconda3/bin/activate\n"
    "conda activate testbed\n"
    "cd /testbed\n"
    "git config --global --add safe.directory /testbed\n"
    f"{PIP_OFFLINE}-e . </dev/null\n"
)


def setup_script(repo: str) -> str:
    if repo == "scikit-learn/scikit-learn":  # as the public harness installs it
        return environment(repo) + SETUP.replace("-e .", "--no-use-pep517 -e .")
    return SETUP


LOST = (124, 137)  # `timeout` expired, or the process was killed (memory): no evidence


def image_for(instance_id: str) -> str:
    """The public SWE-bench image of an instance; its name follows from the id alone."""
    return f"swebench/sweb.eval.x86_64.{instance_id.replace('__', '_1776_').lower()}:latest"


def suite_script(
    instance: Instance, file_timeout_s: int, jobs: int, files: Sequence[str] = ()
) -> str:
    """Run `files`, or every test file that exists at the base commit."""
    folder, command = SUITES[instance.repo]
    base = instance.base_commit
    if files:
        listing = "cat > /tmp/files <<'ASSAY_FILES'\n" + "\n".join(files) + "\nASSAY_FILES\n"
    else:
        listing = (
            f"git ls-tree -r --name-only {base} -- {folder}"
            f" | grep -E '{files_pattern(instance.repo)}' | sort > /tmp/files\n"
        )
    return (
        f"{setup_script(instance.repo)}"
        f"{listing}"
        # the patch cannot hide a regression by editing the tests that would show it
        f"xargs -a /tmp/files git checkout {base} -- || {{ echo ASSAY_NO_TESTS; exit 98; }}\n"
        "run_one() {\n"
        "  local out rc\n"
        f'  out=$(timeout -k 5 {file_timeout_s} {command} "$1" 2>&1 </dev/null); rc=$?\n'
        f'  {{ flock 9; printf \'%s\\n\' "{_BEGIN}$1" "$out" "ASSAY_FILE_END $1 $rc $SECONDS"; }}'
        " 9>/tmp/assay.lock\n"
        "}\n"
        "export -f run_one\n"
        f"echo '{START}'\n"
        f"xargs -a /tmp/files -P {jobs} -I{{}} bash -c 'run_one \"$1\"' _ {{}}\n"
        f"echo '{END}'\n"
    )


def on_base(script: str) -> str:
    return "exec 2>&1\ncd /testbed\n" + script


def suite_executed(r: RunResult) -> bool:
    """Evidence (and safe to cache): the patch did not apply, or the tests started and then
    either finished or hit the overall time limit."""
    return apply_failed(r.log) or (START in r.log and (r.timed_out or END in r.log))


@dataclass
class SuiteRun:
    tests: dict[str, dict[str, str]] = field(default_factory=dict)  # finished file -> statuses
    lost: set[str] = field(default_factory=set)  # started but timed out or killed
    file_seconds: dict[str, int] = field(default_factory=dict)
    cut_short: bool = False  # the overall limit ended it: some files never started


def parse_suite(repo: str, log: str) -> SuiteRun:
    out = SuiteRun()
    block: list[str] = []
    for line in log.splitlines():
        if line.startswith(_BEGIN):
            block = []
        elif m := _FILE.match(line):
            path, rc, secs = m.group(1), int(m.group(2)), int(m.group(3))
            out.file_seconds[path] = secs
            if rc in LOST:
                out.lost.add(path)
            else:
                found = parse_log(repo, "\n".join([DJANGO_FILE + path, *block]))
                # pytest's own tests run inner sessions whose results also appear in the log
                out.tests[path] = {t: s for t, s in found.items() if t.startswith(path)}
        else:
            block.append(line)
    return out


def stable_passes(runs: Sequence[SuiteRun]) -> dict[str, set[str]]:
    """file -> tests that pass in every base run. Files lost in any base run are left out."""
    files = set.intersection(*(set(r.tests) for r in runs))
    return {
        f: set.intersection(*({t for t, s in r.tests[f].items() if s == "PASSED"} for r in runs))
        for f in files
    }


def newly_failing(stable: dict[str, set[str]], run: SuiteRun) -> dict[str, set[str]]:
    """file -> stable tests that fail, error or vanish. A file with no result says nothing."""
    out = {}
    for f, passing in stable.items():
        if f in run.tests:
            got = run.tests[f]
            bad = {t for t in passing if got.get(t, "MISSING") in ("FAILED", "ERROR", "MISSING")}
            if bad:
                out[f] = bad
    return out


class SuiteStage:
    name = "suite"

    def __init__(
        self,
        timeout_s: int,
        file_timeout_s: int,
        jobs: int = 2,
        base_runs: int = 2,
        retry_timeout_s: int = 0,
        evidence_limit: int = 20,
    ) -> None:
        """`retry_timeout_s`: limit for a second try of the files that hit the per-file limit,
        run without the rest of the suite. 0 means no second try."""
        self.timeout_s, self.file_timeout_s = timeout_s, file_timeout_s
        self.jobs, self.base_runs = jobs, base_runs
        self.retry_timeout_s = retry_timeout_s
        self.evidence_limit = evidence_limit

    def run(self, instance: Instance, candidate: Candidate, context: StageContext) -> StageResult:
        sandbox = context.sandbox
        if sandbox is None:
            raise StageError("stage 2 needs a sandbox")
        image = image_for(instance.instance_id)
        seconds = 0.0

        def execute(script: str) -> RunResult:
            nonlocal seconds
            res = sandbox.run(image, script, self.timeout_s)
            seconds += res.seconds
            if not suite_executed(res):
                raise StageError(f"{instance.instance_id}: no evidence, exit {res.exit_code}")
            return res

        def measure(wrap: Callable[[str], str], files: Sequence[str] = ()) -> tuple[SuiteRun, str]:
            script = suite_script(instance, self.file_timeout_s, self.jobs, files)
            res = execute(wrap(script))
            log = res.log
            run = parse_suite(instance.repo, log)
            run.cut_short = res.timed_out
            if run.lost and self.retry_timeout_s:  # which files are slow depends on the machine
                slow = suite_script(instance, self.retry_timeout_s, self.jobs, sorted(run.lost))
                retry = parse_suite(instance.repo, execute(wrap(slow)).log)
                run.tests |= retry.tests
                run.file_seconds |= retry.file_seconds
                run.lost -= set(retry.tests)
            return run, log

        def patched(script: str) -> str:
            return with_patch(candidate.patch, script)

        def base_run(i: int) -> SuiteRun:
            # the comment makes each base repetition its own cache entry
            return measure(lambda script: on_base(script) + f"# base run {i}\n")[0]

        base = [base_run(i) for i in range(self.base_runs)]
        stable = stable_passes(base)
        if not any(stable.values()):
            raise StageError(f"{instance.instance_id}: no test passes at the base commit")

        run, log = measure(patched)
        applied = not apply_failed(log)
        bad = newly_failing(stable, run) if applied else {}
        unconfirmed: list[str] = []
        if bad:  # a regression counts only if it shows again
            second, _ = measure(patched, sorted(bad))
            unconfirmed = sorted(f for f in bad if f not in second.tests)
            repeat = newly_failing({f: stable[f] for f in bad}, second)
            bad = {f: both for f in bad if (both := bad[f] & repeat.get(f, set()))}

        names = sorted(t for tests in bad.values() for t in tests)
        lost = sorted(f for f in stable if applied and f not in run.tests)
        compared = [f for f in stable if f in run.tests]
        features = {
            "new_failures": float(bool(names)),
            "log_new_failures": math.log1p(len(names)),
            "files_with_new_failures": float(len(bad)),
            "files_lost": float(len(lost)),
            "patch_not_applied": float(not applied),
            "share_of_files_compared": len(compared) / len(stable),
        }
        evidence = [f"newly failing: {t}" for t in names[: self.evidence_limit]]
        evidence += [f"no result with the patch: {f}" for f in lost[:10]]
        evidence += [
            f"no result at the base commit: {f}"
            for f in sorted(set().union(*(r.lost for r in base)))
        ]
        evidence += [f"new failure, but no result when run again: {f}" for f in unconfirmed]
        if any(r.cut_short for r in base):
            evidence.append("a base run hit the overall time limit")
        if not applied:
            evidence.append("the patch does not apply")
        return StageResult(
            score=1.0 if names or not applied else 0.0,
            features=features,
            seconds=seconds,
            evidence=evidence,
        )
