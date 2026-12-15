"""Reading test-run logs. Shared by the labels and by stage 2; knows nothing about gold data.

Parsers mirror swebench/harness/log_parsers/python.py (swebench 5.0.2), except that sympy test
names are qualified by file, because a run spans several files.
"""

from __future__ import annotations

import re

from assay.sandbox.docker import RunResult

START, END = ">>>>> Start Test Output", ">>>>> End Test Output"
TEST_FILE = r"(^|/)(test_[^/]*|[^/]*_test|unittest_[^/]*)\.py$"
PIP = "python -m pip install "
PIP_OFFLINE = PIP + "--no-index --no-build-isolation --no-deps "  # containers have no network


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


def parse_log(repo: str, log: str) -> dict[str, str]:
    block = _block(log)
    if repo == "sympy/sympy":
        return _sympy(block)
    return _pytest(block, options=repo in ("psf/requests", "pylint-dev/pylint"))


# bash's report of a child killed by SIGKILL (the OOM killer): its tests are missing, not failed
KILLED = re.compile(r"line \d+: +\d+ Killed")


def executed(r: RunResult) -> bool:
    """The run is evidence: it reported a failed patch apply, timed out in the tests, or ran
    the tests to the end marker with no process killed on the way.

    Anything else (a container that never started or died, an OOM kill) is no evidence about
    the patch and must never become a label: "tests missing" would read as "wrong".
    """
    if "ASSAY_APPLY_FAILED" in r.log:
        return True
    if START not in r.log:
        return False
    return r.timed_out or (END in r.log and not KILLED.search(r.log))
