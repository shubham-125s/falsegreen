"""Run a bash script in a throwaway container (hard rule 5).

Each run starts a fresh container from the image (`--rm`), so the patch always lands on a fresh
copy of the repo. Isolation: no network, memory/CPU/pid limits, all Linux capabilities dropped,
no privilege gain. The SWE-bench images own /testbed and their Python env as root, so the run
stays root inside the container, but without capabilities (D-020).
"""

from __future__ import annotations

import hashlib
import secrets
import subprocess
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from pydantic import BaseModel

HARNESS_VERSION = "assay-sandbox-2"  # bump when how a run executes changes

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
        memory_by_repo: Mapping[str, str] | None = None,
    ) -> None:
        self.proc, self.popen, self.docker = proc, popen, docker
        self.memory = memory
        # SWE-bench images are named after the instance: `.matplotlib_1776_matplotlib-24570:`
        self.memory_by_image = {
            f".{repo.replace('/', '_1776_').lower()}-": m
            for repo, m in (memory_by_repo or {}).items()
        }
        self.flags = self._flags(memory, cpus, pids)
        self._special = {k: self._flags(m, cpus, pids) for k, m in self.memory_by_image.items()}

    @classmethod
    def from_config(
        cls, cfg: Mapping[str, Any], proc: Proc = subprocess.run, popen: Popen = subprocess.Popen
    ) -> DockerSandbox:
        return cls(
            proc,
            popen,
            docker=cfg["docker"],
            memory=cfg["memory"],
            cpus=cfg["cpus"],
            memory_by_repo=cfg.get("memory_by_repo"),
        )

    @staticmethod
    def _flags(memory: str, cpus: str, pids: int) -> list[str]:
        return [
            "--network",
            "none",
            f"--memory={memory}",
            f"--cpus={cpus}",
            f"--pids-limit={pids}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
        ]

    def flags_for(self, image: str) -> list[str]:
        return next((f for key, f in self._special.items() if key in image), self.flags)

    @property
    def max_memory_bytes(self) -> int:
        """The largest limit any container can get: what the number of workers is based on."""
        limits = (self.memory, *self.memory_by_image.values())
        return max(int(float(m.lower().removesuffix("g")) * 1024**3) for m in limits)

    def version(self, image: str) -> str:
        """Everything about a run that is not in (image, script, timeout): part of the cache key."""
        return f"{HARNESS_VERSION} " + " ".join(self.flags_for(image))

    @property
    def fingerprint(self) -> str:
        """`version` of an image without a limit of its own; goes into the run summaries."""
        return self.version("")

    def capacity(self) -> tuple[int, int]:
        """(CPUs, memory bytes) of the Docker engine."""
        out = _text(self._cli("info", "--format", "{{.NCPU}} {{.MemTotal}}").stdout).split()
        return int(out[0]), int(out[1])

    def image_size(self, image: str) -> int:
        res = self._cli("image", "inspect", "--format", "{{.Size}}", image)
        return int(_text(res.stdout).strip() or 0) if res.returncode == 0 else 0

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
            *self.flags_for(image),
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
