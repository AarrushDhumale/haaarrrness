from __future__ import annotations

import shutil

import pytest

from haaarrr.sandbox import (
    SandboxConfig,
    SandboxUnavailableError,
    build_sandbox_command,
    select_wrapper,
)
from haaarrr.tools.bash import bash_tool
from haaarrr.tools.tool import ToolContext
from tests.helpers import temp_dir


def test_none_sandbox_runs_plain_bash() -> None:
    assert build_sandbox_command("echo hi", "/tmp/proj", None) == ["bash", "-c", "echo hi"]
    assert build_sandbox_command("echo hi", "/tmp/proj", SandboxConfig(mode="none")) == [
        "bash",
        "-c",
        "echo hi",
    ]


def test_bwrap_command_shape_and_network_toggle() -> None:
    argv = build_sandbox_command(
        "ls", "/home/me/proj", SandboxConfig(mode="bwrap"), which=lambda _: "/usr/bin/bwrap"
    )
    assert argv[0] == "bwrap"
    assert "--unshare-net" in argv
    assert "--ro-bind" in argv
    bind_idx = argv.index("--bind")
    assert argv[bind_idx + 1 : bind_idx + 3] == ["/home/me/proj", "/home/me/proj"]
    assert argv[-3:] == ["bash", "-c", "ls"]

    net_argv = build_sandbox_command(
        "ls",
        "/home/me/proj",
        SandboxConfig(mode="bwrap", allow_network=True),
        which=lambda _: "/usr/bin/bwrap",
    )
    assert "--unshare-net" not in net_argv


def test_docker_and_podman_command_shape() -> None:
    argv = build_sandbox_command(
        "pytest",
        "/home/me/proj",
        SandboxConfig(mode="docker", image="python:3.14"),
        which=lambda name: "/usr/bin/docker" if name == "docker" else None,
    )
    assert argv[:2] == ["docker", "run"]
    assert "--network" in argv and argv[argv.index("--network") + 1] == "none"
    assert "/home/me/proj:/workspace:rw" in argv
    assert "python:3.14" in argv
    assert argv[-3:] == ["bash", "-c", "pytest"]

    pod = build_sandbox_command(
        "ls",
        "/home/me/proj",
        SandboxConfig(mode="podman", allow_network=True),
        which=lambda name: "/usr/bin/podman" if name == "podman" else None,
    )
    assert pod[0] == "podman"
    assert "--network" not in pod


def test_explicit_missing_wrapper_raises_but_auto_falls_back() -> None:
    with pytest.raises(SandboxUnavailableError):
        select_wrapper(SandboxConfig(mode="bwrap"), which=lambda _: None)
    assert select_wrapper(SandboxConfig(mode="auto"), which=lambda _: None) is None
    assert build_sandbox_command("ls", "/tmp/p", SandboxConfig(mode="auto"), which=lambda _: None) == [
        "bash",
        "-c",
        "ls",
    ]
    assert select_wrapper(
        SandboxConfig(mode="auto"), which=lambda n: "/bin/" + n if n == "docker" else None
    ) == "docker"


@pytest.mark.asyncio
async def test_bash_tool_can_write_inside_sandbox() -> None:
    if shutil.which("bwrap") is None:
        pytest.skip("bubblewrap not installed")
    d = temp_dir()
    ctx = ToolContext(cwd=d, sandbox=SandboxConfig(mode="bwrap"))
    out = await bash_tool.execute({"command": "echo hi > out.txt && cat out.txt"}, ctx)
    assert out.strip() == "hi"
    assert (open(f"{d}/out.txt", encoding="utf-8")).read().strip() == "hi"
