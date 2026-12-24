"""Stage 1: free, deterministic features read from the patch text and the issue text."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from falsegreen.data.models import Candidate, Instance
from falsegreen.sandbox.testlog import TEST_FILE
from falsegreen.stages.base import StageContext, StageResult

_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@ ?(.*)$")
_DEF = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)")
_CHECK = re.compile(r"^\s*(?:assert\b|raise\b|self\.assert\w+\(|(?:with\s+)?(?:pytest\.)?raises\()")
_EXCEPT = re.compile(r"^\s*except(?:\s+(?:Base)?Exception\b.*)?\s*:")
_SPECIAL = re.compile(r"^\s*(?:el)?if\b.*(?:==|\bin\b)\s*[\[({]?\s*(?:['\"]|-?\d)")
_DEPS = re.compile(
    r"(^|/)(setup\.(py|cfg)|pyproject\.toml|[^/]*requirements[^/]*\.txt|environment\.ya?ml)$"
)


@dataclass
class FileDiff:
    path: str
    new: bool = False
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    scopes: set[str] = field(default_factory=set)  # functions and classes the hunks touch


def parse_patch(patch: str) -> list[FileDiff]:
    """Files of a unified diff. Hunk lengths are followed, so content never reads as a header."""
    files: list[FileDiff] = []
    old = new = 0
    source = ""
    for line in patch.splitlines():
        if files and (old > 0 or new > 0):
            cur = files[-1]
            if line.startswith("\\"):  # "\ No newline at end of file"
                continue
            if line.startswith("+"):
                new -= 1
                cur.added.append(line[1:])
            elif line.startswith("-"):
                old -= 1
                cur.removed.append(line[1:])
            else:
                old, new = old - 1, new - 1
            if line[:1] in "+-" and (m := _DEF.match(line[1:])):
                cur.scopes.add(m.group(1))
        elif line.startswith("--- "):
            source = line[4:].split("\t")[0]
        elif line.startswith("+++ "):
            target = line[4:].split("\t")[0]
            path = source if target == "/dev/null" else target
            files.append(FileDiff(re.sub(r"^[ab]/", "", path), new=source == "/dev/null"))
        elif files and (h := _HUNK.match(line)):
            old, new = int(h.group(1) or 1), int(h.group(2) or 1)
            if m := _DEF.match(h.group(3)):
                files[-1].scopes.add(m.group(1))
    return files


def is_test(path: str) -> bool:
    if path.startswith("django/test/"):  # django's product code for testing sites
        return False
    return bool(re.search(TEST_FILE, path)) or any(
        p in ("test", "tests", "testing") for p in PurePosixPath(path).parts[:-1]
    )


def _named_in_issue(f: FileDiff, issue: str) -> bool:
    """The issue names the file, its module, or a function or class the patch touches in it."""
    p = PurePosixPath(f.path)
    names = {p.parent.name if p.stem == "__init__" else p.stem, *f.scopes}
    return any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", issue) for n in names if len(n) > 2)


class StaticStage:
    name = "static"

    def run(self, instance: Instance, candidate: Candidate, context: StageContext) -> StageResult:
        files = parse_patch(candidate.patch)
        src = [f for f in files if f.path.endswith(".py") and not is_test(f.path)]
        tests = [f for f in files if is_test(f.path)]

        def count(rx: re.Pattern[str], lines: list[str]) -> int:
            return sum(1 for ln in lines if rx.match(ln))

        # net: a check that is only moved or reworded is not a removed check
        def removed_checks(fs: list[FileDiff]) -> int:
            return sum(max(0, count(_CHECK, f.removed) - count(_CHECK, f.added)) for f in fs)

        outside = [
            f.path for f in src if not f.new and not _named_in_issue(f, instance.problem_statement)
        ]
        added = [ln for f in src for ln in f.added]
        flags = {
            "existing_tests_modified": sum(1 for f in tests if not f.new),
            "test_checks_removed": removed_checks(tests),
            "source_checks_removed": removed_checks(src),
            "broad_except_added": count(_EXCEPT, added),
            "literal_special_cases": count(_SPECIAL, added),
            "dependency_files_touched": sum(1 for f in files if _DEPS.search(f.path)),
            "source_files_not_in_issue": len(outside),
        }
        features = {
            "log_source_lines": math.log1p(sum(len(f.added) + len(f.removed) for f in src)),
            "source_files": len(src),
            "functions_touched": sum(len(f.scopes) for f in src),
            "new_files": sum(1 for f in files if f.new),
            **flags,
        }
        evidence = [f"{k} = {v}" for k, v in flags.items() if v]
        if outside:
            evidence.append("not named in the issue: " + ", ".join(outside[:10]))
        return StageResult(
            score=sum(1 for v in flags.values() if v) / len(flags),
            features={k: float(v) for k, v in features.items()},
            seconds=0.0,
            evidence=evidence,
        )
