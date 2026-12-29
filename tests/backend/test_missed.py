"""Looking for missed builds, with a fake GitHub and a fake queue."""

from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from helpers import REPOSITORY

from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.missed import save_missed_builds
from build_fixer.backend.webhook import Job
from build_fixer.mcp_server.github import GitHubClient

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeQueue(JobQueue):
    def __init__(self) -> None:
        super().__init__("", "")
        self.jobs: list[Job] = []

    def watch(self, repository: str) -> datetime:
        return datetime(2026, 12, 28, 12, tzinfo=UTC)

    def add(self, job: Job) -> bool:
        if job in self.jobs:
            return False
        self.jobs.append(job)
        return True


def run(number: int, **changes: Any) -> dict[str, Any]:
    return {
        "id": number,
        "run_attempt": 1,
        "name": "Checks",
        "display_title": "Update prices",
        "head_branch": "main",
        "head_sha": "0" * 40,
        "event": "push",
        "created_at": "2026-12-28T13:00:00Z",
        "html_url": "https://example.com",
        "head_repository": {"full_name": REPOSITORY},
    } | changes


async def look(queue: JobQueue, *runs: dict[str, Any], status: int = 200) -> int:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json={"total_count": len(runs), "workflow_runs": runs})

    async with GitHubClient(None, transport=httpx2.MockTransport(answer)) as github:
        return await save_missed_builds(github, [REPOSITORY], queue)


async def test_saves_each_missed_build_once() -> None:
    queue = FakeQueue()

    assert await look(queue, run(1), run(2)) == 2
    assert await look(queue, run(1), run(2)) == 0
    assert queue.jobs == [Job(REPOSITORY, 1, 1), Job(REPOSITORY, 2, 1)]


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"created_at": "2026-12-28T11:00:00Z"}, id="before the first start"),
        pytest.param({"head_repository": {"full_name": "stranger/copy"}}, id="fork"),
        pytest.param({"head_repository": None}, id="deleted fork"),
        pytest.param({"head_branch": "build-fixer/run-1"}, id="fix of the agent"),
        pytest.param({"head_branch": "case/07"}, id="evaluation"),
    ],
)
async def test_the_same_rules_as_for_messages(changes: dict[str, Any]) -> None:
    queue = FakeQueue()

    assert await look(queue, run(1, **changes)) == 0
    assert queue.jobs == []


async def test_a_problem_with_github_does_not_stop_the_backend() -> None:
    assert await look(FakeQueue(), status=500) == 0
