"""Attacks the sandbox in real Docker containers. Set up the sandbox first, then run:

pytest -m docker
"""

import io
import subprocess
import tarfile
from pathlib import Path

import anyio
import pytest

from build_fixer.sandbox.config import SandboxConfig, load_sandbox_config
from build_fixer.sandbox.sandbox import LABEL, Sandbox, SandboxRun

pytestmark = [pytest.mark.anyio, pytest.mark.docker]

DATA = Path(__file__).parent / "data"
REAL_CONFIG = load_sandbox_config(Path(__file__).parents[2] / "config" / "sandbox.toml")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# If this ever runs, the install step has run code of the repository.
TRAP = """
from pathlib import Path
Path("/work/code/trap-was-run").touch()
"""


def small_config(**limits: int) -> SandboxConfig:
    return SandboxConfig.model_validate(
        {
            "limits": REAL_CONFIG.limits.model_dump() | {"memory_mb": 256} | limits,
            "project": {"test_command": ["python", "check.py"], "source_folder": "src"},
        }
    )


def project(check: str, *, lock: str | None = None) -> bytes:
    files = {
        "pyproject.toml": (DATA / "pyproject.toml").read_text(encoding="utf-8"),
        "uv.lock": lock or (DATA / "uv.lock").read_text(encoding="utf-8"),
        "trap.py": TRAP,
        "src/trap_shop.py": "NAME = 'trap shop'\n",
        "check.py": check,
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, text in files.items():
            member = tarfile.TarInfo(f"octo-shop-c43c271/{path}")
            member.size = len(text.encode())
            tar.addfile(member, io.BytesIO(text.encode()))
    return buffer.getvalue()


async def run(check: str, **limits: int) -> SandboxRun:
    result = await Sandbox(small_config(**limits)).run_tests(project(check))
    assert leftovers() == ""
    return result


def leftovers() -> str:
    commands = (["ps", "--all"], ["volume", "ls"])
    return "".join(
        subprocess.run(  # noqa: S603
            ["docker", *command, "--quiet", "--filter", f"label={LABEL}"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for command in commands
    )


async def test_runs_the_code_with_its_packages() -> None:
    result = await run(
        "import iniconfig, trap_shop\n"
        "from pathlib import Path\n"
        "assert not Path('trap-was-run').exists()\n"
        "print('hello from', trap_shop.NAME)"
    )

    assert (result.step, result.outcome, result.exit_code) == ("tests", "passed", 0)
    assert result.output.decode().strip() == "hello from trap shop"


async def test_a_failed_test_is_reported() -> None:
    result = await run("raise SystemExit(3)")

    assert (result.step, result.outcome, result.exit_code) == ("tests", "failed", 3)


async def test_other_checks_run_in_their_own_containers() -> None:
    config = small_config().model_dump()
    # The tests leave a file behind. The other check must not see it.
    config["project"]["other_checks"] = [
        {
            "name": "Lint",
            "command": ["python", "-c", "import os; raise SystemExit(os.path.exists('/tmp/x'))"],
        },
        {"name": "Types", "command": ["python", "-c", "raise SystemExit(4)"]},
    ]
    sandbox = Sandbox(SandboxConfig.model_validate(config))

    result = await sandbox.run_tests(project("open('/tmp/x', 'w').close()"))

    assert (result.outcome, result.exit_code, result.failed_checks) == ("failed", 4, ("Types",))
    assert leftovers() == ""


async def test_the_tests_have_no_internet() -> None:
    result = await run(
        "import socket\n"
        "print(sorted(name for _, name in socket.if_nameindex()))\n"
        "for address in ('1.1.1.1', '172.17.0.1', '192.168.1.1'):\n"
        "    try:\n"
        "        socket.create_connection((address, 443), timeout=3)\n"
        "    except OSError as error:\n"
        "        print(error.strerror)\n"
        "    else:\n"
        "        raise SystemExit('connected')"
    )

    assert result.outcome == "passed"
    assert result.output.decode().count("Network is unreachable") == 3


async def test_our_settings_do_not_reach_the_container(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "value-that-must-stay-outside")

    result = await run("import os\nprint(sorted(os.environ))\nprint(sorted(os.environ.values()))")

    assert result.outcome == "passed"
    assert b"GITHUB_TOKEN" not in result.output
    assert b"must-stay-outside" not in result.output


async def test_the_tests_are_a_normal_user_and_can_write_only_temporary_files() -> None:
    result = await run(
        "import os\n"
        "from pathlib import Path\n"
        "assert os.getuid() == 1000\n"
        "assert 'CapEff:\\t0000000000000000' in Path('/proc/self/status').read_text()\n"
        "Path('/tmp/file').write_text('works')\n"
        "for folder in ('/work/code', '/work/venv', '/home/runner', '/etc'):\n"
        "    try:\n"
        "        Path(folder, 'file').write_text('x')\n"
        "    except OSError:\n"
        "        continue\n"
        "    raise SystemExit(f'could write to {folder}')"
    )

    assert result.outcome == "passed", result.output


async def test_a_test_that_never_ends_is_stopped() -> None:
    # It ignores the polite signal, so it has to be killed.
    result = await run(
        "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(600)",
        test_seconds=2,
    )

    assert result.outcome == "timeout"
    assert result.duration_seconds < 20


async def test_a_test_that_uses_too_much_memory_is_stopped() -> None:
    result = await run("data = bytearray(1_000_000_000)\nprint('it fits')")

    assert result.outcome == "out_of_memory"


async def test_a_test_cannot_start_endless_processes() -> None:
    result = await run(
        "import subprocess\n"
        "running = []\n"
        "try:\n"
        "    for _ in range(200):\n"
        "        running.append(subprocess.Popen(['sleep', '60']))\n"
        "except OSError:\n"
        "    print('stopped')",
        max_processes=30,
    )

    assert result.output.decode().strip() == "stopped"


async def test_only_the_end_of_a_long_output_is_kept() -> None:
    result = await run("print('x' * 3_000_000)\nprint('the end')")

    assert result.is_cut
    assert len(result.output) == 1_000_000
    assert result.output.endswith(b"the end\n")


async def test_a_lock_file_that_does_not_fit_stops_the_install_step() -> None:
    lock = (DATA / "uv.lock").read_text(encoding="utf-8").replace("2.3.0", "2.1.0")

    result = await Sandbox(small_config()).run_tests(project("print('ran')", lock=lock))

    assert (result.step, result.outcome) == ("install", "failed")
    assert leftovers() == ""


async def test_cleans_up_when_it_is_stopped_from_outside() -> None:
    """The time limit of the MCP tool stops the sandbox like this."""
    with anyio.move_on_after(6) as scope:
        await Sandbox(small_config()).run_tests(project("import time\ntime.sleep(600)"))

    assert scope.cancelled_caught
    assert leftovers() == ""
