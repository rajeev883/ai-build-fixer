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


async def test_waits_when_docker_reports_too_much_memory_late(tmp_path: Path) -> None:
    # The first answer is "killed", and only the second one says why.
    asked = tmp_path / "asked"
    sandbox = with_fake_docker(
        tmp_path,
        f"""
from pathlib import Path
asked = Path({str(asked)!r})
if args[0] == "inspect":
    print("exited 137", "true" if asked.exists() else "false")
    asked.touch()
""",
    )

    assert (await sandbox.run_tests(b"")).outcome == "out_of_memory"


async def test_a_killed_container_without_a_reason_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("build_fixer.sandbox.sandbox.MEMORY_REPORT_SECONDS", 0.5)
    sandbox = with_fake_docker(tmp_path, "if args[0] == 'inspect': print('exited 137 false')")

    assert (await sandbox.run_tests(b"")).outcome == "failed"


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


def fake_checks(folder: Path, **exit_codes: int) -> Sandbox:
    """Each check prints its name and ends with its exit code. The others end with 0."""
    codes = {name.lower(): code for name, code in exit_codes.items()}
    return with_fake_docker(
        folder,
        f"""
codes = {codes!r}
name = args[-1] if args[0] == "inspect" else next((a for a in args if a.startswith("--name")), "")
check = name.rpartition("-")[2]
if args[0] == "inspect":
    print("exited", codes.get(check, 0), "false")
elif args[0] == "run":
    print(f"output of {{check}}")
""",
    )


async def test_all_checks_pass(tmp_path: Path) -> None:
    result = await fake_checks(tmp_path).run_tests(b"")

    assert (result.outcome, result.exit_code, result.failed_checks) == ("passed", 0, ())
    assert result.output.decode().split("\n") == [
        "=== Tests: passed ===",
        "output of tests",
        "=== Lint: passed ===",
        "=== Formatting: passed ===",
        "=== Types: passed ===",
        "",
    ]


async def test_one_failed_check_is_enough_and_comes_last(tmp_path: Path) -> None:
    result = await fake_checks(tmp_path, Lint=1).run_tests(b"")

    assert (result.outcome, result.exit_code) == ("failed", 1)
    assert result.failed_checks == ("Lint",)
    assert result.output.endswith(b"=== Lint: failed ===\noutput of lint\n")
    assert b"output of tests" in result.output


async def test_the_other_checks_have_the_same_guards_as_the_tests() -> None:
    sandbox = Sandbox(CONFIG)
    check = CONFIG.project.other_checks[0]
    tests = sandbox.container_arguments("tests", volume="v", container="c")
    lint = sandbox.container_arguments("tests", volume="v", container="c", check=check)

    assert lint[: -len(check.command)] == tests[: -len(CONFIG.project.test_command)]
    assert lint[-len(check.command) :] == check.command
