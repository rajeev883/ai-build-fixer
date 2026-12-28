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

from build_fixer.mcp_server import github as github_module
from build_fixer.mcp_server import logs
from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.audit import AuditLog
from build_fixer.mcp_server.github import GitHubClient
from build_fixer.mcp_server.server import create_server

pytestmark = pytest.mark.anyio

REPOSITORY = "rajeev883/build-fixer-sample-app"
# Selected fields of GitHub's real answer about our build broken on purpose.
DATA = Path(__file__).parent / "data"
FAILED_RUNS = (DATA / "failed_runs.json").read_bytes()
JOBS = (DATA / "jobs.json").read_bytes()
JOB_LOG = (DATA / "tests_job.log").read_bytes()

RUN_ID = 52233996492
FAILED_JOB_ID = 161528024352
LOG_ADDRESS = "https://logs.example.com/tests-job.log?signature=abc"

Answer = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Harness:
    """The MCP server, a fake GitHub and the audit log, ready for one test."""

    def __init__(self, audit_path: Path) -> None:
        self.audit_path = audit_path
        self.requests: list[httpx2.Request] = []
        self.answer: Answer = lambda request: httpx2.Response(200, content=FAILED_RUNS)
        self.delay_seconds = 0.0
        self.timeout_seconds = 5.0

    async def _fake_github(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        await anyio.sleep(self.delay_seconds)
        return self.answer(request)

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
    harness.answer = lambda request: httpx2.Response(
        200, json={"total_count": 0, "workflow_runs": []}
    )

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
    harness.answer = lambda request: httpx2.Response(
        status, headers=headers, text="GitHub's own text"
    )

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
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise problem

    harness.answer = fail

    result = await harness.call("list_failed_runs", {"repository": REPOSITORY})

    assert result.is_error
    assert expected in text(result)


@pytest.mark.parametrize("body", ["not JSON", "{}"])
async def test_explains_an_unknown_answer(harness: Harness, body: str) -> None:
    harness.answer = lambda request: httpx2.Response(200, text=body)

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
    def crash(request: httpx2.Request) -> httpx2.Response:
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


def answer_with_logs(request: httpx2.Request) -> httpx2.Response:
    """Answer like GitHub: the list of jobs, then the address of a log, then the log."""
    if request.url == LOG_ADDRESS:
        return httpx2.Response(200, content=JOB_LOG)
    if request.url.path == f"/repos/{REPOSITORY}/actions/runs/{RUN_ID}/jobs":
        return httpx2.Response(200, content=JOBS)
    if request.url.path == f"/repos/{REPOSITORY}/actions/jobs/{FAILED_JOB_ID}/logs":
        return httpx2.Response(302, headers={"Location": LOG_ADDRESS})
    return httpx2.Response(404)


@pytest.fixture
def logs_harness(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> Harness:
    """remove_secrets() has its own tests. Here a simple fake shows whether it is used."""
    monkeypatch.setattr(logs, "remove_secrets", lambda text: text.replace("2 failed", "[REMOVED]"))
    harness.answer = answer_with_logs
    return harness


async def test_gets_the_log_of_the_failed_job(logs_harness: Harness) -> None:
    result = await logs_harness.call("get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID})

    assert not result.is_error, text(result)
    assert result.structured_content is not None
    assert result.structured_content["total_failed_jobs"] == 1
    [job] = result.structured_content["failed_jobs"]
    assert job["name"] == "Tests"
    assert job["failed_steps"] == ["Run Tests"]
    assert (job["total_lines"], job["is_cut"]) == (283, True)
    assert "E       assert 0 == 10000" in job["log"].splitlines()
    assert "[REMOVED], 16 passed" in job["log"]


async def test_shows_as_many_lines_as_asked(logs_harness: Harness) -> None:
    result = await logs_harness.call(
        "get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID, "last_lines": 1}
    )

    assert result.structured_content is not None
    [job] = result.structured_content["failed_jobs"]
    assert job["log"] == "Cleaning up orphan processes"


async def test_does_not_send_the_token_to_the_log_storage(logs_harness: Harness) -> None:
    await logs_harness.call("get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID})

    sent_to = {
        request.url.host: "Authorization" in request.headers for request in logs_harness.requests
    }
    assert sent_to == {"api.github.com": True, "logs.example.com": False}


async def test_nothing_is_shown_if_removing_secrets_fails(
    logs_harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(text: str) -> str:
        raise ValueError(text)

    monkeypatch.setattr(logs, "remove_secrets", broken)

    result = await logs_harness.call("get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID})

    assert result.is_error
    assert text(result) == "Error executing tool get_run_logs"


async def test_reads_every_page_of_jobs_but_only_five_logs(logs_harness: Harness) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/logs"):
            return httpx2.Response(200, text="log")
        first = 1 if request.url.params["page"] == "1" else 5
        jobs = [
            {"id": number, "name": f"job {number}", "conclusion": "failure", "html_url": None}
            for number in range(first, first + 4)
        ]
        return httpx2.Response(200, json={"total_count": 8, "jobs": jobs})

    logs_harness.answer = answer

    result = await logs_harness.call("get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID})

    assert result.structured_content is not None
    assert result.structured_content["total_failed_jobs"] == 8
    assert [job["job_id"] for job in result.structured_content["failed_jobs"]] == [1, 2, 3, 4, 5]


@pytest.mark.parametrize(
    ("log_answer", "expected"),
    [
        (httpx2.Response(410), "deleted this log"),
        (httpx2.Response(302, headers={"Location": "http://logs.example.com/"}), "do not know"),
        (httpx2.Response(200, text="x" * 101), "larger than"),
    ],
)
async def test_explains_log_problems(
    logs_harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    log_answer: httpx2.Response,
    expected: str,
) -> None:
    monkeypatch.setattr(github_module, "MAX_LOG_BYTES", 100)
    logs_harness.answer = lambda request: (
        log_answer if request.url.path.endswith("/logs") else answer_with_logs(request)
    )

    result = await logs_harness.call("get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID})

    assert result.is_error
    assert expected in text(result)


async def test_explains_an_expired_log_address(logs_harness: Harness) -> None:
    logs_harness.answer = lambda request: (
        httpx2.Response(403) if request.url == LOG_ADDRESS else answer_with_logs(request)
    )

    result = await logs_harness.call("get_run_logs", {"repository": REPOSITORY, "run_id": RUN_ID})

    assert result.is_error
    assert "Could not download the log (status 403)" in text(result)


async def test_get_run_logs_refuses_other_repositories(logs_harness: Harness) -> None:
    result = await logs_harness.call("get_run_logs", {"repository": "someone/else", "run_id": 1})

    assert result.is_error
    assert "not in the allowed list" in text(result)
    assert logs_harness.requests == []
