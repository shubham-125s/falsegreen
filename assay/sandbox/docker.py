"""Run a bash script in a throwaway container: no network, memory/CPU/pid limits (hard rule 5)."""

from __future__ import annotations

import hashlib
import secrets
import subprocess
import time
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel

Proc = Callable[..., subprocess.CompletedProcess[bytes]]
Popen = Callable[..., Any]


class RunResult(BaseModel):
    log: str
    exit_code: int
    timed_out: bool
    seconds: float


class Sandbox(Protocol):
    def run(self, image: str, script: str, timeout_s: int) -> RunResult: ...


def with_patch(patch: str, script: str) -> str:
    """Write the patch to /testbed, apply it with the harness's three fallbacks, then `script`."""
    if not patch.endswith("\n"):
        patch += "\n"
    tag = "ASSAY_PATCH_" + hashlib.sha256(patch.encode()).hexdigest()[:16]
    return (
        "exec 2>&1\n"  # set -x traces (incl. the test-output markers) must interleave with stdout
        "cd /testbed\n"
        f"cat > /tmp/assay.diff <<'{tag}'\n{patch}{tag}\n"
        "git apply --verbose /tmp/assay.diff || git apply --verbose --reject /tmp/assay.diff"
        " || patch --batch --fuzz=5 -p1 -i /tmp/assay.diff"
        " || { echo ASSAY_APPLY_FAILED; exit 97; }\n" + script
    )


def _text(b: bytes | str | None) -> str:
    if isinstance(b, bytes):
        b = b.decode("utf-8", "replace")
    return (b or "").replace("\r\n", "\n")


class DockerSandbox:
    def __init__(
        self,
        proc: Proc = subprocess.run,
        popen: Popen = subprocess.Popen,
        docker: str = "docker",
        memory: str = "3g",
        cpus: str = "2",
        pids: int = 1024,
    ) -> None:
        self.proc, self.popen, self.docker = proc, popen, docker
        self.limits = [f"--memory={memory}", f"--cpus={cpus}", f"--pids-limit={pids}"]

    def _cli(self, *args: str, **kw: Any) -> subprocess.CompletedProcess[bytes]:
        return self.proc([self.docker, *args], capture_output=True, check=False, **kw)

    def pull(self, image: str) -> None:
        if self._cli("image", "inspect", image).returncode != 0:
            res = self._cli("pull", image)
            if res.returncode != 0:
                raise RuntimeError(f"docker pull {image} failed: {_text(res.stderr)[-500:]}")

    def remove(self, image: str) -> None:
        self._cli("image", "rm", "-f", image)

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        self.pull(image)  # only on a real run: a cached rerun needs no image at all
        name = f"assay-{secrets.token_hex(6)}"
        cmd = [
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            "--network",
            "none",
            *self.limits,
            image,
            "bash",
            "-s",
        ]
        start = time.monotonic()
        p = self.popen(
            [self.docker, *cmd],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        timed_out = False
        try:
            out, _ = p.communicate(script.encode("utf-8"), timeout=timeout_s)
        except subprocess.TimeoutExpired:
            # Kill the container first: until it stops, the docker client keeps the pipes open,
            # and on Windows waiting for them (what subprocess.run does) hangs forever.
            timed_out = True
            self._cli("kill", name)
            out, _ = p.communicate(timeout=120)
        return RunResult(
            log=_text(out),
            exit_code=-1 if timed_out else p.returncode,
            timed_out=timed_out,
            seconds=time.monotonic() - start,
        )
