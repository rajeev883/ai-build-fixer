"""Tests for run_tests_in_sandbox, through a real MCP client. No container is started."""

import httpx2
import pytest
from harness import REPOSITORY, Harness, text
from test_code import make_archive, read_archive

from build_fixer.mcp_server import code
from build_fixer.sandbox.errors import SandboxError
from build_fixer.sandbox.sandbox import SandboxRun

pytestmark = pytest.mark.anyio

ARCHIVE = make_archive({"src/app.py": b"print('hello')\n"})
TOOL = "run_tests_in_sandbox"


@pytest.fixture(autouse=True)
def github_sends_the_code(harness: Harness) -> None:
    harness.answer = lambda request: httpx2.Response(200, content=ARCHIVE)


async def test_tests_the_code_of_the_chosen_commit(harness: Harness) -> None:
    result = await harness.call(TOOL, {"repository": REPOSITORY, "ref": "c43c271"})

    assert result.structured_content == {
        "repository": REPOSITORY,
        "step": "tests",
        "outcome": "passed",
        "exit_code": 0,
        "duration_seconds": 1.5,
        "is_cut": False,
        "failed_checks": [],
        "output": "4 passed",
    }
    assert harness.requests[0].url.path == f"/repos/{REPOSITORY}/tarball/c43c271"
    assert harness.sandbox.archives == [ARCHIVE]


async def test_a_failed_test_is_an_answer_and_not_an_error(harness: Harness) -> None:
    harness.sandbox.run = SandboxRun(
        "tests", "failed", 1, 2.0, b"password=hunter2-test\n1 failed\n", False
    )

    result = await harness.call(TOOL, {"repository": REPOSITORY})

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["outcome"] == "failed"
    # The output goes to the model, so secrets are removed here too.
    assert result.structured_content["output"] == "password=[REMOVED]\n1 failed"


async def test_a_sandbox_problem_is_explained(harness: Harness) -> None:
    harness.sandbox.error = SandboxError("Docker is not running.")

    result = await harness.call(TOOL, {"repository": REPOSITORY})

    assert result.is_error
    assert "Docker is not running." in text(result)
    assert [entry["outcome"] for entry in harness.audit_entries()] == ["error"]


async def test_other_repositories_never_reach_the_sandbox(harness: Harness) -> None:
    result = await harness.call(TOOL, {"repository": "someone/else"})

    assert result.is_error
    assert harness.requests == []
    assert harness.sandbox.archives == []


async def test_a_huge_repository_never_reaches_the_sandbox(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(code, "MAX_UNPACKED_BYTES", 10)

    result = await harness.call(TOOL, {"repository": REPOSITORY})

    assert result.is_error
    assert "too large" in text(result)
    assert harness.sandbox.archives == []


async def test_only_the_sandbox_tool_gets_more_time(harness: Harness) -> None:
    harness.timeout_seconds = 0.1
    harness.delay_seconds = 0.5

    slow = await harness.call(TOOL, {"repository": REPOSITORY})
    stopped = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert not slow.is_error
    assert "stopped after 0.1 seconds" in text(stopped)


async def test_tests_the_code_with_one_changed_file(harness: Harness) -> None:
    change = {"path": "src/app.py", "text": "print('fixed')\n"}

    result = await harness.call(TOOL, {"repository": REPOSITORY, "changed_file": change})

    assert not result.is_error
    [archive] = harness.sandbox.archives
    assert read_archive(archive) == {"src/app.py": b"print('fixed')\n"}
    # Only reading: nothing was sent to GitHub.
    assert {request.method for request in harness.requests} == {"GET"}
