"""Label building (docs/PREREGISTRATION.md, "Definitions"). Pure functions; no containers.

The log parsers are in falsegreen/sandbox/testlog.py, which holds nothing derived from gold data.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath

from falsegreen.data.models import Candidate
from falsegreen.sandbox.testlog import (
    DJANGO_FILE,
    END,
    PIP,
    PIP_OFFLINE,
    START,
    by_module,
    environment,
    files_pattern,
    parse_log,
)

__all__ = ["END", "START", "parse_log"]  # re-exported: the parsers are shared with stage 2


Status = Mapping[str, str]


def official_files(test_patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(\S+) b/", test_patch, flags=re.M)


def _without_files(line: str, files: Sequence[str]) -> str:
    """A test command without the official files (or django modules) at its end."""
    modules = [f.removeprefix("tests/").removesuffix(".py").replace("/", ".") for f in files]
    words = line.split(" ")
    while words and words[-1] in {*files, *modules}:
        words.pop()
    return " ".join(words)


def build_script(
    eval_script: str, test_patch: str, base: str, *, extended: bool, repo: str = ""
) -> str:
    """The official eval script, offline; with extended=True it runs E, not the official files."""
    files = official_files(test_patch)
    joined = " ".join(files)
    lines = [
        PIP_OFFLINE + ln.removeprefix(PIP) if ln.startswith(PIP) else ln
        for ln in eval_script.splitlines()
    ]
    added = re.findall(r"^diff --git a/\S+ b/(\S+)\nnew file mode", test_patch, flags=re.M)
    if not extended and not added:
        return environment(repo) + "\n".join(lines) + "\n"
    checkout = f"git checkout {base} {joined}"
    if checkout not in lines:
        raise ValueError(f"eval script has no line {checkout!r}")
    listings = []
    for d in sorted({str(PurePosixPath(f).parent) for f in files}):
        where = "" if d == "." else f" -- {d}/"
        listings.append(f"git ls-tree --name-only {base}{where} | grep -E '{files_pattern(repo)}'")
    define = [
        f"E_FILES=$( {{ printf '%s\\n' {joined}; {'; '.join(listings)}; }}"
        " | sort -u | tr '\\n' ' ')",
        'echo "ASSAY_E_FILES: $E_FILES"',
    ]
    out: list[str] = []
    in_tests = replaced = False
    for ln in lines:
        if extended and ln == checkout and not any(x.startswith("E_FILES=") for x in out):
            out += define
        if START in ln:
            in_tests = True
        elif END in ln:
            in_tests = False
        if ln == checkout:
            listed = "$E_FILES" if extended else joined
            ln = f"git checkout {base} {listed}"
            if added:  # git resets nothing if one of the files does not exist at the base commit
                at_base = f"$(git ls-tree -r --name-only {base} -- {listed})"
                ln = f"git checkout {base} {at_base}; rm -f {' '.join(added)}"
        elif extended and in_tests and (command := _without_files(ln, files)) != ln:
            # one process per file, as the harness runs its files: no cross-file interference,
            # and a file that fails to import affects only itself
            if repo == "django/django":
                command = f'echo "{DJANGO_FILE}$f"; {by_module(command)}'
            ln, replaced = f'for f in $E_FILES; do {command} "$f"; done', True
        out.append(ln)
    if extended and not replaced:  # the official files would run and pass for the extended set
        raise ValueError("the test command does not end with the official files")
    return environment(repo) + "\n".join(out) + "\n"


def _official_status(test: str, status: Status) -> str | None:
    """grading.py `_resolve_case`: the dataset cut some parametrised names at a space. Such a name
    stands for every test it begins, if they agree on pass or fail."""
    if test in status or test.count("[") <= test.count("]"):
        return status.get(test)
    found = [s for name, s in status.items() if name.startswith(test)]
    agree = len({s in ("PASSED", "XFAIL") for s in found}) == 1
    return found[0] if agree else None


def officially_resolved(
    repo: str, status: Status, f2p: Sequence[str], p2p: Sequence[str], files: Sequence[str] = ()
) -> bool:
    """grading.py rules: every F2P passes (or xfails); every P2P passes, xfails or is skipped."""
    if repo in ("sympy/sympy", "django/django"):  # official names are bare: drop our file prefix
        parts = [(*k.partition("::"), v) for k, v in status.items()]
        # no file: a django run without our markers, which holds the official files only
        status = {name: v for f, _, name, v in parts if not files or not f or f in files}
    return all(_official_status(t, status) in ("PASSED", "XFAIL") for t in f2p) and all(
        _official_status(t, status) in ("PASSED", "XFAIL", "SKIPPED") for t in p2p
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


def normalise(patch: str) -> str:
    lines = [ln.rstrip() for ln in patch.splitlines() if not ln.startswith("index ")]
    return "\n".join(lines).strip("\n")


def dedupe(cands: Sequence[Candidate]) -> list[tuple[Candidate, int]]:
    """One (representative, group size) per distinct patch; representative = first entry by name."""
    groups: dict[str, list[Candidate]] = {}
    for c in sorted(cands, key=lambda c: c.submitter):
        groups.setdefault(normalise(c.patch), []).append(c)
    return sorted(((g[0], len(g)) for g in groups.values()), key=lambda x: x[0].submitter)


def sample(
    groups: Sequence[tuple[Candidate, int]], k: int, seed: int
) -> list[tuple[Candidate, int]]:
    if not groups:
        return []
    rng = random.Random(f"{seed}:{groups[0][0].instance_id}")  # independent of instance order
    picked = rng.sample(list(groups), min(k, len(groups)))
    return sorted(picked, key=lambda x: x[0].submitter)
