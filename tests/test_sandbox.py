from __future__ import annotations

import subprocess
from typing import Any

from assay.sandbox.docker import DockerSandbox, with_patch


class FakeProc:
    def __init__(self, timeout: bool = False) -> None:
        self.timeout = timeout
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((cmd, kw))
        if self.timeout and cmd[1] == "run":
            raise subprocess.TimeoutExpired(cmd, kw["timeout"], output=b"partial\r\n")
        return subprocess.CompletedProcess(cmd, 0, stdout=b"out\n", stderr=b"")


def test_run_is_isolated_and_sends_bytes() -> None:
    proc = FakeProc()
    res = DockerSandbox(proc=proc, memory="3g", cpus="2").run("img", "echo hi\n", timeout_s=60)
    cmd, kw = proc.calls[0]
    assert cmd[:2] == ["docker", "run"]
    assert cmd[cmd.index("--network") : cmd.index("--network") + 2] == ["--network", "none"]
    assert "--memory=3g" in cmd and "--cpus=2" in cmd and "--rm" in cmd
    assert kw["input"] == b"echo hi\n"  # bytes: no \r\n translation on Windows
    assert (res.log, res.exit_code, res.timed_out) == ("out\n", 0, False)


def test_timeout_kills_the_container_and_keeps_partial_output() -> None:
    proc = FakeProc(timeout=True)
    res = DockerSandbox(proc=proc).run("img", "sleep 999\n", timeout_s=1)
    assert res.timed_out and res.log == "partial\n"
    kill = proc.calls[1][0]
    assert (
        kill[:2] == ["docker", "kill"]
        and kill[2] == proc.calls[0][0][proc.calls[0][0].index("--name") + 1]
    )


def test_with_patch_applies_with_harness_fallbacks_before_the_script() -> None:
    s = with_patch("diff --git a/x b/x\n+y", "EVAL\n")
    assert s.startswith("exec 2>&1\n")
    assert s.index("cat > /tmp/assay.diff") < s.index("git apply --verbose /tmp/assay.diff")
    assert "patch --batch --fuzz=5 -p1 -i /tmp/assay.diff" in s
    assert "ASSAY_APPLY_FAILED" in s
    assert "+y\n" in s  # a missing final newline is added so the heredoc closes
    assert s.endswith("EVAL\n")
