"""Reading test-run logs. Shared by the labels and by stage 2; knows nothing about gold data.

Parsers mirror swebench/harness/log_parsers/python.py (swebench 5.0.2), except that sympy and
django test names are qualified by file, because a run spans several files.
"""

from __future__ import annotations

import re

from falsegreen.sandbox.docker import RunResult

START, END = ">>>>> Start Test Output", ">>>>> End Test Output"
TEST_FILE = r"(^|/)(test_[^/]*|[^/]*_test|unittest_[^/]*)\.py$"
DJANGO_FILE = "ASSAY_FILE "  # printed before each test file: django's own log does not name it
PIP = "python -m pip install "
PIP_OFFLINE = PIP + "--no-index --no-build-isolation --no-deps "  # containers have no network


def files_pattern(repo: str) -> str:
    """Names of test files, for grep -E. The text is part of the cache key of every run."""
    return TEST_FILE.replace(")\\.py", "|tests)\\.py") if repo == "django/django" else TEST_FILE


def environment(repo: str) -> str:
    """scikit-learn's OpenMP code starts one thread per CPU of the host, not of the container, and
    then crawls: 22 s became more than 900 s."""
    return "export OMP_NUM_THREADS=2\n" if repo == "scikit-learn/scikit-learn" else ""


def by_module(command: str) -> str:
    """django's runner takes module names: a shell command that takes a file path instead."""
    return f"""bash -c 'l=${{1#tests/}}; l=${{l%.py}}; exec {command} "${{l//\\//.}}"' _"""


def _block(log: str) -> list[str]:
    lines = log.splitlines()
    start = next((i for i, ln in enumerate(lines) if START in ln), None)
    if start is None:  # logs from older harness versions have no markers: use all of it
        return lines
    end = next((i for i in range(start + 1, len(lines)) if END in lines[i]), len(lines))
    return lines[start + 1 : end]


_STATUSES = ("FAILED", "PASSED", "SKIPPED", "ERROR", "XFAIL")
_OPTION = re.compile(r"(.*?)\[(.*)\]")


def _pytest(block: list[str], options: bool) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in block:
        if not line.startswith(_STATUSES):
            continue
        if line.startswith("FAILED"):
            line = line.replace(" - ", " ")
        parts = line.split()
        if len(parts) <= 1 or (parts[0] == "SKIPPED" and re.match(r"^\[\d+\]$", parts[1])):
            continue
        name = parts[1]
        m = _OPTION.search(name) if options else None
        if m:
            main, opt = m.groups()
            if opt.startswith("/") and not opt.startswith("//") and "*" not in opt:
                opt = "/" + opt.split("/")[-1]
            name = f"{main}[{opt}]"
        out[name] = parts[0]
    return out


def _sympy(block: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    current = ""
    for raw in block:
        line = raw.strip()
        if m := re.match(r"^(\S+\.py)\[\d+\]", line):
            current = m.group(1)
        elif m := re.match(r"^_+ (\S+\.py):(\S+) _+$", line):
            out[f"{m.group(1)}::{m.group(2)}"] = "FAILED"
        elif line.startswith("test_"):
            name, _, mark = line.rpartition(" ")
            # s/f/X = skipped/xfail/xpass: not failures (the harness maps only ok/F/E)
            status = {
                "ok": "PASSED",
                "F": "FAILED",
                "E": "ERROR",
                "s": "SKIPPED",
                "f": "XFAIL",
                "X": "PASSED",
            }.get(mark)
            if status:
                out[f"{current}::{name.split()[0]}"] = status
    return out


def _pytest_v2(block: list[str]) -> dict[str, str]:
    """Names may contain spaces; older pytest versions put the status at the end of the line."""
    out: dict[str, str] = {}
    for raw in block:
        line = re.sub(r"[\x01-\x1f]", "", re.sub(r"\[(\d+)m", "", raw))
        if line.startswith(_STATUSES):
            if line.startswith("FAILED"):
                line = line.split(" - ", 1)[0]
            status, *name = line.split()
            if name and not (status == "SKIPPED" and re.match(r"^\[\d+\]$", name[0])):
                out[" ".join(name)] = status
        elif line.endswith(_STATUSES):
            *name, status = line.split()
            if name:
                out[" ".join(name)] = status
    return out


def _django(block: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    current, started = "", None
    for raw in block:
        line = raw.strip()
        if line.startswith(DJANGO_FILE):
            current, started = line.removeprefix(DJANGO_FILE), None
            continue
        found: list[tuple[str, str]] = []
        if "--version is equivalent to version" in line:
            found.append(("--version is equivalent to version", "PASSED"))
        if " ... " in line:
            started = line.split(" ... ")[0]
        if m := re.match(r"^(.*) \.\.\.(?: ok| OK|  OK)$", line):
            found.append((m.group(1), "PASSED"))
        if " ... skipped" in line:
            found.append((line.split(" ... skipped")[0], "SKIPPED"))
        for word, status in (("FAIL", "FAILED"), ("ERROR", "ERROR")):
            if line.endswith(f" ... {word}"):
                found.append((line.split(f" ... {word}")[0], status))
            if line.startswith(f"{word}: "):
                found.append((line.split()[1], status))
        if line.startswith("ok") and started is not None:  # output came between "..." and "ok"
            found.append((started, "PASSED"))
        out |= {f"{current}::{name}": status for name, status in found}
    return out


def parse_log(repo: str, log: str) -> dict[str, str]:
    block = _block(log)
    if repo == "sympy/sympy":
        return _sympy(block)
    if repo == "django/django":
        return _django(block)
    if repo in ("astropy/astropy", "scikit-learn/scikit-learn", "sphinx-doc/sphinx"):
        return _pytest_v2(block)
    if repo == "matplotlib/matplotlib":
        buttons = (("MouseButton.LEFT", "1"), ("MouseButton.RIGHT", "3"))
        for name, number in buttons:
            block = [ln.replace(name, number) for ln in block]
    return _pytest(block, options=repo in ("psf/requests", "pylint-dev/pylint"))


def apply_failed(log: str) -> bool:
    """No fallback applied the patch, or the last one undid it: after `git apply --reject` applied
    a part, `patch --batch` takes that part for an already applied patch and reverses it."""
    return "ASSAY_APPLY_FAILED" in log or "Assuming -R." in log.split(START, 1)[0]


# bash's report of a child killed by SIGKILL (the OOM killer): its tests are missing, not failed
KILLED = re.compile(r"line \d+: +\d+ Killed")


def executed(r: RunResult) -> bool:
    """The run is evidence: it reported a failed patch apply, timed out in the tests, or ran
    the tests to the end marker with no process killed on the way.

    Anything else (a container that never started or died, an OOM kill) is no evidence about
    the patch and must never become a label: "tests missing" would read as "wrong".
    """
    if apply_failed(r.log):
        return True
    if START not in r.log:
        return False
    return r.timed_out or (END in r.log and not KILLED.search(r.log))
