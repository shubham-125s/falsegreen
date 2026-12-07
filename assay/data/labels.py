"""Label building (docs/PREREGISTRATION.md, "Definitions"). Pure functions; no containers.

Parsers mirror swebench/harness/log_parsers/python.py (swebench 5.0.2), except that sympy test
names are qualified by file, because the extended test set spans several files.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath

from assay.data.models import Candidate

START, END = ">>>>> Start Test Output", ">>>>> End Test Output"
TEST_FILE = r"(^|/)(test_[^/]*|[^/]*_test|unittest_[^/]*)\.py$"
PIP = "python -m pip install "
PIP_OFFLINE = PIP + "--no-index --no-build-isolation --no-deps "  # containers have no network

Status = Mapping[str, str]


def official_files(test_patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(\S+) b/", test_patch, flags=re.M)


def build_script(eval_script: str, test_patch: str, base: str, *, extended: bool) -> str:
    """The official eval script, offline; with extended=True it runs E, not the official files."""
    joined = " ".join(official_files(test_patch))
    lines = [
        PIP_OFFLINE + ln.removeprefix(PIP) if ln.startswith(PIP) else ln
        for ln in eval_script.splitlines()
    ]
    if not extended:
        return "\n".join(lines) + "\n"
    checkout = f"git checkout {base} {joined}"
    if checkout not in lines:
        raise ValueError(f"eval script has no line {checkout!r}")
    listings = []
    for d in sorted({str(PurePosixPath(f).parent) for f in official_files(test_patch)}):
        where = "" if d == "." else f" -- {d}/"
        listings.append(f"git ls-tree --name-only {base}{where} | grep -E '{TEST_FILE}'")
    define = [
        f"E_FILES=$( {{ printf '%s\\n' {joined}; {'; '.join(listings)}; }}"
        " | sort -u | tr '\\n' ' ')",
        'echo "ASSAY_E_FILES: $E_FILES"',
    ]
    out: list[str] = []
    in_tests = False
    for ln in lines:
        if ln == checkout and not any(x.startswith("E_FILES=") for x in out):
            out += define
        if START in ln:
            in_tests = True
        elif END in ln:
            in_tests = False
        if ln == checkout:
            ln = ln.removesuffix(joined) + "$E_FILES"
        elif in_tests and ln.endswith(" " + joined):
            # one process per file, as the harness runs its files: no cross-file interference,
            # and a file that fails to import affects only itself
            ln = f'for f in $E_FILES; do {ln.removesuffix(joined)}"$f"; done'
        out.append(ln)
    return "\n".join(out) + "\n"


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


def officially_resolved(
    repo: str, status: Status, f2p: Sequence[str], p2p: Sequence[str], files: Sequence[str] = ()
) -> bool:
    """grading.py rules: every F2P passes (or xfails); every P2P passes, xfails or is skipped."""
    if repo == "sympy/sympy":  # official sympy names are bare; keep only the official files
        status = {
            k.split("::")[-1]: v
            for k, v in status.items()
            if not files or k.split("::")[0] in files
        }
    return all(status.get(t) in ("PASSED", "XFAIL") for t in f2p) and all(
        status.get(t) in ("PASSED", "XFAIL", "SKIPPED") for t in p2p
    )


def label(gold_runs: Sequence[Status], cand_runs: Sequence[Status]) -> tuple[int, list[str]]:
    """1 if a test passing in every gold run fails, errors or is missing in every candidate run."""
    stable = set.intersection(*({t for t, s in r.items() if s == "PASSED"} for r in gold_runs))
    broken = sorted(
        t
        for t in stable
        if all(r.get(t, "MISSING") in ("FAILED", "ERROR", "MISSING") for r in cand_runs)
    )
    return (1 if broken else 0), broken


def _normalise(patch: str) -> str:
    lines = [ln.rstrip() for ln in patch.splitlines() if not ln.startswith("index ")]
    return "\n".join(lines).strip("\n")


def dedupe(cands: Sequence[Candidate]) -> list[tuple[Candidate, int]]:
    """One (representative, group size) per distinct patch; representative = first entry by name."""
    groups: dict[str, list[Candidate]] = {}
    for c in sorted(cands, key=lambda c: c.submitter):
        groups.setdefault(_normalise(c.patch), []).append(c)
    return sorted(((g[0], len(g)) for g in groups.values()), key=lambda x: x[0].submitter)


def sample(
    groups: Sequence[tuple[Candidate, int]], k: int, seed: int
) -> list[tuple[Candidate, int]]:
    if not groups:
        return []
    rng = random.Random(f"{seed}:{groups[0][0].instance_id}")  # independent of instance order
    picked = rng.sample(list(groups), min(k, len(groups)))
    return sorted(picked, key=lambda x: x[0].submitter)
