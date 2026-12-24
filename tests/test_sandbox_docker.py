"""Real-container checks (M2 acceptance). Skipped where no Docker engine is reachable."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from falsegreen.sandbox.docker import DockerSandbox

IMAGE = "bash:5.2"  # official bash image (alpine): has wget, nslookup and ip


def _docker() -> str | None:
    exe = shutil.which("docker")
    if not exe:
        return None
    ok = subprocess.run([exe, "version", "--format", "{{.Server.Version}}"], capture_output=True)
    return exe if ok.returncode == 0 else None


DOCKER = _docker()
pytestmark = pytest.mark.skipif(DOCKER is None, reason="no Docker engine")


@pytest.fixture(scope="module")
def sb() -> DockerSandbox:
    assert DOCKER
    box = DockerSandbox(docker=DOCKER, memory="256m", cpus="1")
    box.pull(IMAGE)
    return box


def test_outbound_connection_fails_inside_the_sandbox(sb: DockerSandbox) -> None:
    script = (
        "command -v wget nslookup ip >/dev/null && echo TOOLS_OK\n"
        "wget -q -T 5 -O /dev/null http://1.1.1.1/ && echo EGRESS_OPEN || echo EGRESS_BLOCKED\n"
        "nslookup example.com >/dev/null 2>&1 && echo DNS_OPEN || echo DNS_BLOCKED\n"
        "ip -o link | grep -v ' lo:' | wc -l\n"
    )
    res = sb.run(IMAGE, script, timeout_s=60)
    assert "TOOLS_OK" in res.log  # a missing tool must not pass as "blocked"
    assert "EGRESS_BLOCKED" in res.log and "EGRESS_OPEN" not in res.log
    assert "DNS_BLOCKED" in res.log
    assert res.log.strip().splitlines()[-1].strip() == "0"  # loopback is the only interface


def test_root_in_the_sandbox_has_no_capabilities(sb: DockerSandbox) -> None:
    script = "touch /tmp/x && chown 1:1 /tmp/x && echo CHOWN_OK || echo CHOWN_DENIED\n"
    res = sb.run(IMAGE, script, timeout_s=60)
    assert "CHOWN_DENIED" in res.log
