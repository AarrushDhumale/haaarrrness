"""sandbox.py: optional OS-level isolation for shell commands.

The path jail keeps file tools inside the project, but `bash` is still a real
shell. When enabled, this module wraps bash in bubblewrap (Linux namespaces),
Docker, or Podman. The project directory is the only writable host path; the
rest of the filesystem is visible read-only (or inside the container image).

Modes:
  none    run bash directly (default; same as before)
  auto    use bubblewrap if available, then docker, then podman; fall back to none
  bwrap   require bubblewrap
  docker  require docker
  podman  require podman
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import Callable, Literal

SandboxMode = Literal["none", "auto", "bwrap", "docker", "podman"]
SANDBOX_MODES: tuple[SandboxMode, ...] = ("none", "auto", "bwrap", "docker", "podman")


class SandboxUnavailableError(RuntimeError):
    """Raised when an explicitly requested sandbox wrapper is not installed."""


@dataclass
class SandboxConfig:
    mode: SandboxMode = "none"
    image: str = "bash:5"
    allow_network: bool = False


def _bwrap_argv(command: str, cwd: str, config: SandboxConfig) -> list[str]:
    argv = [
        "bwrap",
        "--die-with-parent",
        "--unshare-pid",
        "--unshare-uts",
        "--unshare-ipc",
    ]
    if not config.allow_network:
        argv.append("--unshare-net")
    argv += [
        "--ro-bind",
        "/",
        "/",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
    ]
    # A writable scratch /tmp is useful for tests/builds, but if the project is
    # itself under /tmp, bind the project after the tmpfs so it stays writable.
    if not cwd.startswith("/tmp/"):
        argv += ["--tmpfs", "/tmp"]
    argv += ["--bind", cwd, cwd, "--chdir", cwd, "--", "bash", "-c", command]
    return argv


def _container_argv(binary: str, command: str, cwd: str, config: SandboxConfig) -> list[str]:
    argv = [
        binary,
        "run",
        "--rm",
        "--interactive",
        "--workdir",
        "/workspace",
        "--volume",
        f"{cwd}:/workspace:rw",
    ]
    if not config.allow_network:
        argv += ["--network", "none"]
    argv += [config.image, "bash", "-c", command]
    return argv


def select_wrapper(
    config: SandboxConfig,
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    if config.mode == "none":
        return None
    if config.mode == "auto":
        for candidate in ("bwrap", "docker", "podman"):
            if which(candidate):
                return candidate
        return None
    if config.mode == "bwrap":
        if not which("bwrap"):
            raise SandboxUnavailableError("sandbox mode 'bwrap' requested, but bubblewrap is not installed")
        return "bwrap"
    if config.mode == "docker":
        if not which("docker"):
            raise SandboxUnavailableError("sandbox mode 'docker' requested, but docker is not installed")
        return "docker"
    if config.mode == "podman":
        if not which("podman"):
            raise SandboxUnavailableError("sandbox mode 'podman' requested, but podman is not installed")
        return "podman"
    raise SandboxUnavailableError(f"unknown sandbox mode: {config.mode}")


def build_sandbox_command(
    command: str,
    cwd: str,
    config: SandboxConfig | None,
    which: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    """Return the argv to execute a bash command, wrapped if a sandbox is active."""
    if config is None or config.mode == "none":
        return ["bash", "-c", command]
    wrapper = select_wrapper(config, which)
    if wrapper is None:
        return ["bash", "-c", command]
    if wrapper == "bwrap":
        return _bwrap_argv(command, cwd, config)
    return _container_argv(wrapper, command, cwd, config)
