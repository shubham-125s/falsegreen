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
from collections.abc import Sequence
from dataclasses import dataclass, field

from assay.data.models import Candidate, Instance
from assay.sandbox.docker import RunResult, with_patch
from assay.sandbox.testlog import END, PIP_OFFLINE, START, TEST_FILE, parse_log
from assay.stages.base import StageContext, StageError, StageResult

# repo -> (folder holding its tests, test command)
SUITES = {
    "sympy/sympy": (
        "sympy/",
        "env PYTHONWARNINGS=ignore::UserWarning,ignore::SyntaxWarning bin/test --verbose",
    ),
    "pytest-dev/pytest": ("testing/", "pytest -rA"),
    "pylint-dev/pylint": ("tests/", "pytest -rA"),
    "psf/requests": (".", "pytest -rA"),
}
_FILE = re.compile(r"^ASSAY_FILE_END (\S+) (\d+) (\d+)$")
_BEGIN = "ASSAY_FILE_BEGIN "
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
            f"git ls-tree -r --name-only {base} -- {folder} | grep -E '{TEST_FILE}'"
            " | sort > /tmp/files\n"
        )
    return (
        "source /opt/miniconda3/bin/activate\n"
        "conda activate testbed\n"
        "cd /testbed\n"
        "git config --global --add safe.directory /testbed\n"
        f"{PIP_OFFLINE}-e . </dev/null\n"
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
    return "ASSAY_APPLY_FAILED" in r.log or (START in r.log and (r.timed_out or END in r.log))


@dataclass
class SuiteRun:
    tests: dict[str, dict[str, str]] = field(default_factory=dict)  # finished file -> statuses
    lost: set[str] = field(default_factory=set)  # started but timed out or killed
    file_seconds: dict[str, int] = field(default_factory=dict)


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
                found = parse_log(repo, "\n".join(block))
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
        self, timeout_s: int, file_timeout_s: int, jobs: int = 2, base_runs: int = 2
    ) -> None:
        self.timeout_s, self.file_timeout_s = timeout_s, file_timeout_s
        self.jobs, self.base_runs = jobs, base_runs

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

        script = suite_script(instance, self.file_timeout_s, self.jobs)
        # the comment makes each base repetition its own cache entry
        base = [
            parse_suite(instance.repo, execute(on_base(script) + f"# base run {i}\n").log)
            for i in range(self.base_runs)
        ]
        stable = stable_passes(base)
        if not any(stable.values()):
            raise StageError(f"{instance.instance_id}: no test passes at the base commit")

        first = execute(with_patch(candidate.patch, script))
        applied = "ASSAY_APPLY_FAILED" not in first.log
        run = parse_suite(instance.repo, first.log)
        bad = newly_failing(stable, run)
        if bad:  # a regression counts only if it shows again
            again = suite_script(instance, self.file_timeout_s, self.jobs, sorted(bad))
            second = parse_suite(instance.repo, execute(with_patch(candidate.patch, again)).log)
            repeat = newly_failing({f: stable[f] for f in bad}, second)
            bad = {f: both for f in bad if (both := bad[f] & repeat.get(f, set()))}

        names = sorted(t for tests in bad.values() for t in tests)
        lost = sorted(f for f in stable if f in run.lost)
        compared = [f for f in stable if f in run.tests]
        features = {
            "new_failures": float(bool(names)),
            "log_new_failures": math.log1p(len(names)),
            "files_with_new_failures": float(len(bad)),
            "files_lost": float(len(lost)),
            "patch_not_applied": float(not applied),
            "share_of_files_compared": len(compared) / len(stable),
        }
        evidence = [f"newly failing: {t}" for t in names[:20]]
        evidence += [f"no result with the patch: {f}" for f in lost[:10]]
        if not applied:
            evidence.append("the patch does not apply")
        return StageResult(
            score=1.0 if names or not applied else 0.0,
            features=features,
            seconds=seconds,
            evidence=evidence,
        )
