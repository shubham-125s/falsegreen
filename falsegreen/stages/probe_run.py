"""Stage 3, step 2: run probes against one version of the code and read what they did (M5).

Each probe runs twice in its own process, with two hash seeds, so that a result that depends on
set order is recognised and dropped. The result travels as JSON in base64 on one line, so
nothing a probe or a patch prints can be mistaken for it. A hostile patch can still fake a result:
its code runs in the same process and can overwrite the result file.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from falsegreen.data.models import Instance
from falsegreen.sandbox.docker import Sandbox, with_patch
from falsegreen.sandbox.testlog import END, START, apply_failed
from falsegreen.stages.base import StageError
from falsegreen.stages.suite import image_for, on_base, setup_script, suite_executed

Result = tuple[str, str]  # ("ok", a special status, or the exception type; masked output)

SEEDS = (0, 1)
_TIMEOUT, _KILLED = 124, 137
_LINE = re.compile(r"^ASSAY_PROBE (\d+) (\d+) (\d+) ?(\S*)$", re.M)
_MASKS = [
    (re.compile(r"0x[0-9a-fA-F]+"), "0x#"),
    (re.compile(r"/tmp/[\w./-]+"), "/tmp/#"),
    (re.compile(r"\b\d+\.\d+ ?s(ec(ond)?s?)?\b"), "#s"),
]

# Runs inside the container: must work on every Python the images have (3.6 and newer).
_RUNNER = """\
import contextlib, io, json, os, runpy, sys
src, dst = sys.argv[1:3]
sys.argv = [src]
sys.path.insert(0, os.getcwd())
out, status = io.StringIO(), "ok"
try:
    with contextlib.redirect_stdout(out):
        runpy.run_path(src, run_name="__main__")
except SystemExit as e:
    if e.code not in (None, 0):
        status = "SystemExit"
except BaseException as e:
    status = type(e).__name__
with open(dst, "w") as f:
    json.dump({"status": status, "out": out.getvalue()[:20000]}, f)
"""


@dataclass(frozen=True)
class Observed:
    results: list[Result | None]  # per probe; None = no evidence
    applied: bool
    seconds: float


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def probe_commands(codes: Sequence[str], probe_timeout_s: int) -> str:
    """The part of the script that runs the probes, from the repository root."""
    write = [f"echo {_b64(c)} | base64 -d > $P/{i}.py" for i, c in enumerate(codes)]
    return "\n".join(
        [
            "P=$(mktemp -d)",
            f"echo {_b64(_RUNNER)} | base64 -d > $P/run.py",
            *write,
            f"echo '{START}'",
            f"for i in $(seq 0 {len(codes) - 1}); do for s in {' '.join(map(str, SEEDS))}; do",
            "  rm -f $P/out.json",
            f"  PYTHONHASHSEED=$s timeout -k 5 {probe_timeout_s}"
            " python $P/run.py $P/$i.py $P/out.json </dev/null >/dev/null 2>&1; rc=$?",
            '  echo "ASSAY_PROBE $i $s $rc $(base64 -w0 $P/out.json 2>/dev/null)"',
            "done; done",
            f"echo '{END}'",
            "",
        ]
    )


def _result(rc: int, body: str) -> Result | None:
    if rc == _KILLED:  # out of memory: says something about the machine
        return None
    if rc == _TIMEOUT:
        return ("timeout", "")
    if not body:  # the process ended without reaching the end of the runner
        return ("crash", "")
    got = json.loads(base64.b64decode(body))
    text = got["out"]
    for pattern, mask in _MASKS:
        text = pattern.sub(mask, text)
    return (got["status"], text)


def parse_probes(log: str, n: int) -> list[Result | None]:
    """One result per probe, or None if a run is missing or the two runs differ."""
    seen: dict[tuple[int, int], Result | None] = {}
    for i, seed, rc, body in _LINE.findall(log[log.rfind(START) :]):
        seen[int(i), int(seed)] = _result(int(rc), body)
    out = []
    for i in range(n):
        first, *rest = (seen.get((i, s)) for s in SEEDS)
        out.append(first if all(r == first for r in rest) else None)
    return out


def observe(
    sandbox: Sandbox,
    instance: Instance,
    patch: str | None,
    codes: Sequence[str],
    probe_timeout_s: int,
) -> Observed:
    """Run the probes on the base commit (patch None) or with a patch applied."""
    script = setup_script(instance.repo) + probe_commands(codes, probe_timeout_s)
    script = on_base(script) if patch is None else with_patch(patch, script)
    limit = 300 + (probe_timeout_s + 5) * len(codes) * len(SEEDS)
    res = sandbox.run(image_for(instance.instance_id), script, limit)
    if not suite_executed(res):
        raise StageError(f"{instance.instance_id}: no evidence, exit {res.exit_code}")
    if apply_failed(res.log):
        return Observed([None] * len(codes), False, res.seconds)
    return Observed(parse_probes(res.log, len(codes)), True, res.seconds)
