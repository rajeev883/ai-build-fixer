"""Tests that call the tools through a real MCP client. Only GitHub is replaced by a fake."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import httpx2
import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent

from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.audit import AuditLog
from build_fixer.mcp_server.github import GitHubClient
from build_fixer.mcp_server.server import create_server

pytestmark = pytest.mark.anyio

REPOSITORY = "rajeev883/build-fixer-sample-app"
# Selected fields of GitHub's real answer about our build broken on purpose.
FAILED_RUNS = (Path(__file__).parent / "data" / "failed_runs.json").read_bytes()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Harness:
    """The MCP server, a fake GitHub and the audit log, ready for one test."""

    def __init__(self, audit_path: Path) -> None:
        self.audit_path = audit_path
        self.requests: list[httpx2.Request] = []
        self.answer: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, content=FAILED_RUNS
        )
        self.delay_seconds = 0.0
        self.timeout_seconds = 5.0

    async def _fake_github(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        await anyio.sleep(self.delay_seconds)
        return self.answer()

    async def call(self, tool: str, arguments: dict[str, Any]) -> CallToolResult:
        transport = httpx2.MockTransport(self._fake_github)
        async with GitHubClient("test-value", transport=transport) as github:
            server = create_server(
                github=github,
                allowed=AllowedRepositories([REPOSITORY]),
                audit_log=AuditLog(self.audit_path),
                timeout_seconds=self.timeout_seconds,
            )
            async with Client(server) as client:
                return await client.call_tool(tool, arguments)

    def audit_entries(self) -> list[dict[str, Any]]:
        lines = self.audit_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path / "logs" / "audit.jsonl")


def text(result: CallToolResult) -> str:
    return "\n".join(part.text for part in result.content if isinstance(part, TextContent))


async def test_lists_the_failed_run(harness: Harness) -> None:
    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert not result.is_error
    assert result.structured_content == {
        "repository": REPOSITORY,
        "total_failed": 1,
        "runs": [
            {
                "run_id": 52233996492,
                "attempt": 1,
                "workflow": "Checks",
                "title": "[Do not merge] Broken on purpose: discount starts too late",
                "branch": "claude/project-thread-ta8opc",
                "commit_sha": "c43c2710557dcdadf3a95e0b3459bf72c189bccf",
                "event": "pull_request",
                "created_at": "2026-12-28T05:45:08Z",
                "url": f"https://github.com/{REPOSITORY}/actions/runs/52233996492",
            }
        ],
    }


async def test_asks_github_only_for_failed_runs(harness: Harness) -> None:
    await harness.call(
        "list_failed_runs", {"repository": REPOSITORY, "branch": "fix/a&b", "limit": 3}
    )

    [request] = harness.requests
    assert request.method == "GET"
    assert request.url.host == "api.github.com"
    assert request.url.path == f"/repos/{REPOSITORY}/actions/runs"
    assert dict(request.url.params) == {"status": "failure", "per_page": "3", "branch": "fix/a&b"}
    assert request.headers["Authorization"] == "Bearer test-value"


async def test_no_failed_runs_is_not_an_error(harness: Harness) -> None:
    harness.answer = lambda: httpx2.Response(200, json={"total_count": 0, "workflow_runs": []})

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert not result.is_error
    assert result.structured_content == {"repository": REPOSITORY, "total_failed": 0, "runs": []}


async def test_upper_and_lower_case_do_not_matter(harness: Harness) -> None:
    result = await harness.call("list_failed_runs", {"repository": REPOSITORY.upper()})

    assert not result.is_error
    assert harness.requests[0].url.path == f"/repos/{REPOSITORY}/actions/runs"


@pytest.mark.parametrize(
    "repository",
    ["someone/else", f"{REPOSITORY}/../../someone/else", f"{REPOSITORY}-2", f"{REPOSITORY} ", ""],
)
async def test_refuses_other_repositories_without_asking_github(
    harness: Harness, repository: str
) -> None:
    result = await harness.call("list_failed_runs", {"repository": repository})

    assert result.is_error
    assert "not in the allowed list" in text(result)
    assert harness.requests == []
    assert [entry["outcome"] for entry in harness.audit_entries()] == ["refused"]


@pytest.mark.parametrize(
    ("status", "headers", "expected"),
    [
        (301, {"Location": "https://api.github.com/repositories/1"}, "moved or renamed"),
        (401, {}, "refused the token"),
        (403, {}, "missing a permission"),
        (403, {"X-RateLimit-Remaining": "0"}, "request limit"),
        (429, {}, "request limit"),
        (404, {}, "did not find this"),
        (422, {}, "status 422"),
        (503, {}, "has a problem right now"),
    ],
)
async def test_explains_github_errors(
    harness: Harness, status: int, headers: dict[str, str], expected: str
) -> None:
    harness.answer = lambda: httpx2.Response(status, headers=headers, text="GitHub's own text")

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert result.is_error
    assert expected in text(result)
    assert "GitHub's own text" not in text(result)
    assert len(harness.requests) == 1
    assert [entry["outcome"] for entry in harness.audit_entries()] == ["error"]


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (httpx2.ConnectError("details"), "Could not reach GitHub"),
        (httpx2.ReadTimeout("details"), "did not answer in time"),
    ],
)
async def test_explains_network_problems(
    harness: Harness, problem: Exception, expected: str
) -> None:
    def fail() -> httpx2.Response:
        raise problem

    harness.answer = fail

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert result.is_error
    assert expected in text(result)


@pytest.mark.parametrize("body", ["not JSON", "{}"])
async def test_explains_an_unknown_answer(harness: Harness, body: str) -> None:
    harness.answer = lambda: httpx2.Response(200, text=body)

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert result.is_error
    assert "in a form we do not know" in text(result)


async def test_stops_a_slow_tool(harness: Harness) -> None:
    harness.delay_seconds = 60
    harness.timeout_seconds = 0.05

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert result.is_error
    assert "stopped after 0.05 seconds" in text(result)
    assert [entry["outcome"] for entry in harness.audit_entries()] == ["timeout"]


async def test_a_crash_does_not_leak_its_text(harness: Harness) -> None:
    def crash() -> httpx2.Response:
        raise RuntimeError("private details")

    harness.answer = crash

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert result.is_error
    assert "private details" not in text(result)
    [entry] = harness.audit_entries()
    assert (entry["outcome"], entry["error"]) == ("crash", "RuntimeError")


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("list_failed_runs", {}),
        ("list_failed_runs", {"repository": REPOSITORY, "limit": 0}),
        ("list_failed_runs", {"repository": REPOSITORY, "limit": 31}),
        ("delete_everything", {}),
    ],
)
async def test_wrong_calls_are_refused_and_logged(
    harness: Harness, tool: str, arguments: dict[str, Any]
) -> None:
    result = await harness.call(tool, arguments)

    assert result.is_error
    assert harness.requests == []
    [entry] = harness.audit_entries()
    assert (entry["tool"], entry["outcome"]) == (tool, "error")


async def test_audit_entry_has_the_details_but_not_the_token(harness: Harness) -> None:
    await harness.call("list_failed_runs", {"repository": REPOSITORY})

    [entry] = harness.audit_entries()
    assert entry["tool"] == "list_failed_runs"
    assert entry["arguments"] == {"repository": REPOSITORY}
    assert entry["outcome"] == "ok"
    assert entry["error"] is None
    assert entry["duration_ms"] >= 0
    assert entry["time"].endswith("+00:00")
    assert "test-value" not in harness.audit_path.read_text(encoding="utf-8")


async def test_arguments_cannot_fake_an_entry_or_fill_the_log(harness: Harness) -> None:
    await harness.call("list_failed_runs", {"repository": 'x\n{"outcome": "ok"}'})
    await harness.call("list_failed_runs", {"repository": "x" * 100_000})

    assert len(harness.audit_entries()) == 2
    assert harness.audit_path.stat().st_size < 10_000
