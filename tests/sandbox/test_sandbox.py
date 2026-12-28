"""Tests for the sandbox that need no Docker. A small Python program plays the part of Docker."""

import sys
from pathlib import Path

import pytest

from build_fixer.sandbox.config import load_sandbox_config
from build_fixer.sandbox.errors import SandboxError
from build_fixer.sandbox.sandbox import Sandbox

pytestmark = pytest.mark.anyio

CONFIG = load_sandbox_config(Path(__file__).parents[2] / "config" / "sandbox.toml")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def with_fake_docker(folder: Path, program: str) -> Sandbox:
    path = folder / "docker.py"
    path.write_text(f"import sys\nargs = sys.argv[1:]\n{program}\n", encoding="utf-8")
    return Sandbox(CONFIG, docker=[sys.executable, str(path)])


async def test_explains_that_docker_is_not_installed() -> None:
    sandbox = Sandbox(CONFIG, docker=["there-is-no-such-program"])

    with pytest.raises(SandboxError, match="Install Docker Desktop"):
        await sandbox.run_tests(b"")


async def test_explains_that_docker_is_not_running(tmp_path: Path) -> None:
    sandbox = with_fake_docker(tmp_path, "sys.exit(1)")

    with pytest.raises(SandboxError, match="Start Docker Desktop"):
        await sandbox.run_tests(b"")


async def test_explains_that_the_image_is_missing(tmp_path: Path) -> None:
    sandbox = with_fake_docker(tmp_path, "sys.exit(0 if args[0] == 'version' else 1)")

    with pytest.raises(SandboxError, match="Run this once: .*build_fixer.sandbox"):
        await sandbox.run_tests(b"")


async def test_a_container_that_never_started_is_not_a_failed_test(tmp_path: Path) -> None:
    sandbox = with_fake_docker(
        tmp_path,
        "if args[0] == 'run': print('no space left'); sys.exit(125)\n"
        "if args[0] == 'inspect': print('created 0 false')",
    )

    with pytest.raises(SandboxError, match="no space left"):
        await sandbox.run_tests(b"")


async def test_only_the_install_step_has_internet_and_can_write() -> None:
    sandbox = Sandbox(CONFIG)
    install = sandbox.container_arguments("install", volume="v", container="c")
    tests = sandbox.container_arguments("tests", volume="v", container="c")

    assert "--network=bridge" in install
    assert "--mount=type=volume,src=v,dst=/work" in install
    assert "--network=none" in tests
    assert "--mount=type=volume,src=v,dst=/work,readonly" in tests


@pytest.mark.parametrize("step", ["install", "tests"])
async def test_both_steps_have_all_limits_and_no_folder_of_the_computer(step: str) -> None:
    arguments = Sandbox(CONFIG).container_arguments(
        "install" if step == "install" else "tests", volume="v", container="c"
    )

    assert {
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=1024m",
        "--memory-swap=1024m",
        "--cpus=1.0",
        "--pids-limit=256",
        "--log-driver=none",
    } <= set(arguments)
    assert sum("mount" in argument or "volume" in argument for argument in arguments) == 1
    assert "--privileged" not in arguments
