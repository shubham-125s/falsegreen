from __future__ import annotations

import subprocess
from typing import Any

from falsegreen.sandbox.docker import DockerSandbox, with_patch


class FakeDocker:
    """Fake `subprocess.run` (for docker kill/pull) and `subprocess.Popen` (for docker run).

    With hang=True, `docker run` behaves like the real hang on Windows: communicate() times out
    until the container has been killed.
    """

    def __init__(self, hang: bool = False) -> None:
        self.hang = hang
        self.events: list[str] = []
        self.cmds: list[list[str]] = []
        self.killed = False
        self.stdin = b""

    def run(self, cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        self.cmds.append(cmd)
        self.events.append(cmd[1])
        self.killed = self.killed or cmd[1] == "kill"
        return subprocess.CompletedProcess(cmd, 0, stdout=b"", stderr=b"")

    def popen(self, cmd: list[str], **kw: Any) -> FakeDocker:
        self.cmds.append(cmd)
        self.popen_kw = kw
        return self

    def communicate(
        self, input: bytes | None = None, timeout: float | None = None
    ) -> tuple[bytes, None]:
        self.events.append("communicate")
        if input is not None:
            self.stdin = input
        if self.hang and not self.killed:
            raise subprocess.TimeoutExpired("docker run", timeout or 0)
        return (b"partial\r\n" if self.hang else b"out\n"), None

    @property
    def returncode(self) -> int:
        return 137 if self.hang else 0


def _sandbox(fake: FakeDocker, **kw: Any) -> DockerSandbox:
    return DockerSandbox(proc=fake.run, popen=fake.popen, **kw)


def test_run_is_isolated_and_sends_bytes() -> None:
    fake = FakeDocker()
    res = _sandbox(fake, memory="3g", cpus="2").run("img", "echo hi\n", timeout_s=60)
    assert fake.cmds[0] == ["docker", "image", "inspect", "img"]  # pulled only if missing
    cmd = fake.cmds[1]
    assert cmd[:2] == ["docker", "run"]
    assert cmd[cmd.index("--network") : cmd.index("--network") + 2] == ["--network", "none"]
    assert "--memory=3g" in cmd and "--cpus=2" in cmd and "--rm" in cmd
    assert "--cap-drop=ALL" in cmd and "--security-opt=no-new-privileges" in cmd
    assert fake.stdin == b"echo hi\n"  # bytes: no \r\n translation on Windows
    assert fake.popen_kw["stderr"] == subprocess.STDOUT
    assert (res.log, res.exit_code, res.timed_out) == ("out\n", 0, False)


def test_timeout_kills_the_container_before_collecting_output() -> None:
    # Regression: subprocess.run waited for the pipes forever on Windows because the container
    # kept running; the container must be killed first, then the output collected.
    fake = FakeDocker(hang=True)
    res = _sandbox(fake).run("img", "sleep 999\n", timeout_s=1)
    assert res.timed_out and res.log == "partial\n"
    assert fake.events == ["image", "communicate", "kill", "communicate"]
    name = fake.cmds[1][fake.cmds[1].index("--name") + 1]
    assert fake.cmds[2] == ["docker", "kill", name]


def test_with_patch_applies_with_harness_fallbacks_before_the_script() -> None:
    s = with_patch("diff --git a/x b/x\n+y", "EVAL\n")
    assert s.startswith("exec 2>&1\n")
    assert s.index("cat > /tmp/assay.diff") < s.index("git apply --verbose /tmp/assay.diff")
    assert "patch --batch --fuzz=5 -p1 -i /tmp/assay.diff" in s
    assert "ASSAY_APPLY_FAILED" in s
    assert "+y\n" in s  # a missing final newline is added so the heredoc closes
    assert s.endswith("EVAL\n")


def test_fingerprint_changes_with_any_run_setting() -> None:
    a = _sandbox(FakeDocker(), memory="2g").fingerprint
    assert a == _sandbox(FakeDocker(), memory="2g").fingerprint
    assert a != _sandbox(FakeDocker(), memory="3g").fingerprint


def test_one_repository_can_have_more_memory() -> None:
    fake = FakeDocker()
    cfg = {"docker": "docker", "cpus": "2", "memory": "2g", "memory_by_repo": {"o/big": "4g"}}
    box = DockerSandbox.from_config(cfg, fake.run, fake.popen)
    big, other = (f"swebench/sweb.eval.x86_64.o_1776_{r}-1:latest" for r in ("big", "bigger"))
    plain = _sandbox(FakeDocker(), memory="2g")
    assert box.version(other) == plain.version(other) == plain.fingerprint  # old cache stays valid
    assert "--memory=4g" in box.version(big) and "--memory=2g" not in box.version(big)
    assert box.max_memory_bytes == 4 * 1024**3
    assert "--memory=4g" in box.flags_for(big)
