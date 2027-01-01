"""Runs the tests of a repository in closed Docker containers.

The code of the repository can do anything it wants, so it never runs on the computer itself.
There are two kinds of containers, one after the other:

1. install: has internet, but runs no code of the repository. It unpacks the code and downloads
   the packages from the lock file.
2. tests: runs the tests, without internet and with a read-only disk. The other checks, such as
   lint, run in the same way, each one in a container of its own.

Neither gets a secret, a folder of the computer or the settings of our program. They share one
Docker volume, which is deleted at the end.
"""

import contextlib
import hashlib
import subprocess
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

import anyio
from anyio.abc import Process

from build_fixer.sandbox.config import Check, SandboxConfig
from build_fixer.sandbox.errors import SandboxError

LABEL = "build-fixer-sandbox"
SETUP_COMMAND = "python -m uv run python -m build_fixer.sandbox"
# Read as text, so the line ends of Windows do not change the name of the image.
DOCKERFILE = (Path(__file__).parent / "Dockerfile").read_text(encoding="utf-8")
# The name changes with the Dockerfile, so an old image is never used by mistake.
IMAGE = f"{LABEL}:{hashlib.sha256(DOCKERFILE.encode()).hexdigest()[:12]}"

MAX_OUTPUT_BYTES = 1_000_000
CLEANUP_SECONDS = 30
# Time for Docker itself: starting two containers and cleaning up
DOCKER_SECONDS = 60
# The program "timeout" ends with this code when the time is over.
TIMEOUT_EXIT_CODE = 124
KILLED_EXIT_CODE = 137
# Docker can report "out of memory" a moment later than the end of the container.
MEMORY_REPORT_SECONDS = 3

# --no-build and --no-install-project: building a package would run its code, and this
# container has internet.
INSTALL_SCRIPT = (
    "tar --extract --gzip --strip-components=1 --no-same-owner --directory /work/code"
    " && uv sync --locked --no-install-project --no-install-workspace --no-build --no-progress"
)

# The name of the tests in the list of failed checks
TESTS = "Tests"

Step = Literal["install", "tests"]
Outcome = Literal["passed", "failed", "timeout", "out_of_memory"]


@dataclass(frozen=True)
class SandboxRun:
    step: Step
    outcome: Outcome
    exit_code: int
    duration_seconds: float
    # Raw text from the container. It can contain anything, also orders for the AI model.
    output: bytes
    is_cut: bool
    # Names of the checks that did not pass
    failed_checks: tuple[str, ...] = ()


class Sandbox:
    def __init__(self, config: SandboxConfig, *, docker: Sequence[str] = ("docker",)) -> None:
        self._limits = config.limits
        self._project = config.project
        self._docker_command = tuple(docker)
        # Two runs at the same time could use up the memory of a small computer.
        self._one_at_a_time = anyio.Lock()

    @property
    def longest_seconds(self) -> int:
        return (
            self._limits.install_seconds
            + self._limits.test_seconds * (1 + len(self._project.other_checks))
            + DOCKER_SECONDS
        )

    async def run_tests(self, archive: bytes) -> SandboxRun:
        """Test the code in this .tar.gz, which has everything in one top folder, like GitHub's."""
        async with self._one_at_a_time:
            await self.require_image()
            name = f"{LABEL}-{uuid.uuid4().hex}"
            try:
                await self._must("volume", "create", "--label", LABEL, name)
                installed = await self._run_step("install", name, stdin=archive)
                if installed.outcome != "passed":
                    return installed
                tests = await self._run_step("tests", name)
                if tests.outcome not in ("passed", "failed"):
                    return replace(tests, failed_checks=(TESTS,))
                others = [
                    (check.name, await self._run_step("tests", name, check=check))
                    for check in self._project.other_checks
                ]
                return _join(tests, others)
            finally:
                # Also when the time limit of the tool stops us in the middle of a step.
                with anyio.move_on_after(CLEANUP_SECONDS, shield=True):
                    await self._docker("rm", "--force", *self._containers(name))
                    await self._docker("volume", "rm", "--force", name)

    def _containers(self, name: str) -> list[str]:
        checks = [_container(name, "tests", check) for check in self._project.other_checks]
        return [_container(name, "install"), _container(name, "tests"), *checks]

    async def _run_step(
        self, step: Step, name: str, *, check: Check | None = None, stdin: bytes = b""
    ) -> SandboxRun:
        container = _container(name, step, check)
        seconds = self._limits.install_seconds if step == "install" else self._limits.test_seconds
        start = time.monotonic()
        _, output, is_cut = await self._docker(
            *self.container_arguments(step, volume=name, container=container, check=check),
            stdin=stdin,
        )
        duration = time.monotonic() - start

        # Ask Docker how it ended: its own errors and those of the tests can have the same code.
        end = await self._how_it_ended(container)
        if end is None:
            raise SandboxError(f"Docker could not run the sandbox. {_last_words(output)}")
        exit_code, out_of_memory = end
        if exit_code == KILLED_EXIT_CODE and duration < seconds:
            # Somebody killed it, and not our time limit. Give Docker time to say why.
            give_up_at = time.monotonic() + MEMORY_REPORT_SECONDS
            while not out_of_memory and time.monotonic() < give_up_at:
                await anyio.sleep(0.2)
                _, out_of_memory = await self._how_it_ended(container) or end
        return SandboxRun(
            step=step,
            outcome=_outcome(
                exit_code, out_of_memory=out_of_memory, time_is_over=duration >= seconds
            ),
            exit_code=exit_code,
            duration_seconds=round(duration, 1),
            output=output,
            is_cut=is_cut,
        )

    async def _how_it_ended(self, container: str) -> tuple[int, bool] | None:
        """The exit code, and if it used too much memory. None if the container never ran."""
        code, state, _ = await self._docker(
            "inspect",
            "--format",
            "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}",
            container,
        )
        parts = state.decode(errors="replace").split()
        if code != 0 or len(parts) != 3 or parts[0] != "exited":
            return None
        return int(parts[1]), parts[2] == "true"

    def container_arguments(
        self, step: Step, *, volume: str, container: str, check: Check | None = None
    ) -> list[str]:
        """The arguments of "docker run". All guards of the sandbox are here."""
        limits = self._limits
        environment: Mapping[str, str]
        if step == "install":
            seconds = limits.install_seconds
            command = ["sh", "-c", INSTALL_SCRIPT]
            environment = {}
            # --interactive: the code comes in through standard input.
            options = ["--network=bridge", "--interactive"]
            mount = f"type=volume,src={volume},dst=/work"
        else:
            seconds = limits.test_seconds
            command = self._project.test_command if check is None else check.command
            # The project itself is not installed, so Python must be told where it is.
            environment = {"PYTHONPATH": f"/work/code/{self._project.source_folder}"}
            options = ["--network=none"]
            mount = f"type=volume,src={volume},dst=/work,readonly"
        return [
            "run",
            f"--name={container}",
            f"--label={LABEL}",
            "--pull=never",
            *options,
            f"--mount={mount}",
            "--read-only",
            f"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size={limits.temp_mb}m",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            f"--memory={limits.memory_mb}m",
            # The same number again means: no extra memory on the disk.
            f"--memory-swap={limits.memory_mb}m",
            f"--cpus={limits.cpus}",
            f"--pids-limit={limits.max_processes}",
            # Otherwise Docker would also write all output to the disk.
            "--log-driver=none",
            "--init",
            *(f"--env={key}={value}" for key, value in environment.items()),
            IMAGE,
            # The limit is inside the container, so it also works if our program is gone.
            "timeout",
            "--kill-after=5",
            str(seconds),
            *command,
        ]

    async def require_image(self) -> None:
        """Raise SandboxError if Docker is not running or the sandbox is not set up."""
        code, _, _ = await self._docker("image", "inspect", IMAGE)
        if code == 0:
            return
        code, _, _ = await self._docker("version", "--format", "{{.Server.Version}}")
        if code != 0:
            raise SandboxError("Docker is not running. Start Docker Desktop and try again.")
        raise SandboxError(f"The sandbox is not set up. Run this once: {SETUP_COMMAND}")

    async def _must(self, *arguments: str) -> None:
        code, output, _ = await self._docker(*arguments)
        if code != 0:
            raise SandboxError(f"Docker reported a problem. {_last_words(output)}")

    async def _docker(self, *arguments: str, stdin: bytes = b"") -> tuple[int, bytes, bool]:
        """Run one Docker command. Returns its exit code, the end of its output, and if it is cut.

        Its input is always our own: the MCP server receives its messages through standard input,
        and Docker must not read them.
        """
        try:
            process = await anyio.open_process(
                [*self._docker_command, *arguments],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        except OSError as error:
            raise SandboxError("Docker was not found. Install Docker Desktop first.") from error
        output = bytearray()
        is_cut = False
        # Leaving this block early also stops the Docker command.
        async with process, anyio.create_task_group() as tasks:
            tasks.start_soon(_send, process, stdin)
            if process.stdout is not None:
                async for chunk in process.stdout:
                    output += chunk
                    if len(output) > MAX_OUTPUT_BYTES:
                        is_cut = True
                        del output[:-MAX_OUTPUT_BYTES]
            code = await process.wait()
        return code, bytes(output), is_cut


async def _send(process: Process, data: bytes) -> None:
    if process.stdin is None:
        return
    # The command may end before it has read everything. Its exit code then says why.
    with contextlib.suppress(anyio.BrokenResourceError, anyio.ClosedResourceError):
        if data:
            await process.stdin.send(data)
        await process.stdin.aclose()


def _container(name: str, step: Step, check: Check | None = None) -> str:
    end = f"-{check.name.lower().replace(' ', '-')}" if check else ""
    return f"{name}-{step}{end}"


def _join(tests: SandboxRun, others: Sequence[tuple[str, SandboxRun]]) -> SandboxRun:
    """One result for all checks. It passes only if every check passes."""
    if not others:
        return replace(tests, failed_checks=() if tests.outcome == "passed" else (TESTS,))
    runs = [(TESTS, tests), *others]
    failed = [(name, run) for name, run in runs if run.outcome != "passed"]
    parts = []
    # The failed checks come last, because only the end of a long output is kept.
    for name, run in sorted(runs, key=lambda pair: pair[1].outcome != "passed"):
        parts.append(f"=== {name}: {run.outcome.replace('_', ' ')} ===\n".encode())
        if name == TESTS or run.outcome != "passed":
            parts.append(run.output.rstrip() + b"\n")
    worst = failed[0][1] if failed else tests
    output = b"".join(parts)
    return SandboxRun(
        step="tests",
        outcome=worst.outcome,
        exit_code=worst.exit_code,
        duration_seconds=round(sum(run.duration_seconds for _, run in runs), 1),
        output=output[-MAX_OUTPUT_BYTES:],
        is_cut=len(output) > MAX_OUTPUT_BYTES or any(run.is_cut for _, run in runs),
        failed_checks=tuple(name for name, _ in failed),
    )


def _outcome(exit_code: int, *, out_of_memory: bool, time_is_over: bool) -> Outcome:
    if exit_code == 0:
        return "passed"
    if out_of_memory:
        return "out_of_memory"
    # A test can end with these codes too, so look at the clock as well.
    if time_is_over and exit_code in (TIMEOUT_EXIT_CODE, KILLED_EXIT_CODE):
        return "timeout"
    return "failed"


def _last_words(output: bytes) -> str:
    return output.decode(errors="replace").strip()[-300:]
