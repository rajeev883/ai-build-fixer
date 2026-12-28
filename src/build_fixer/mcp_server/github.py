"""A small read-only GitHub client. It only sends GET requests."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from types import TracebackType
from typing import Self

import httpx2
from pydantic import BaseModel, ValidationError

from build_fixer.mcp_server.errors import GitHubError

API_URL = "https://api.github.com"
API_VERSION = "2026-03-10"
REQUEST_TIMEOUT_SECONDS = 10.0
PAGE_SIZE = 100
MAX_LOG_BYTES = 10_000_000


class WorkflowRun(BaseModel):
    """The fields we use from one GitHub Actions run. GitHub sends many more."""

    id: int
    run_attempt: int
    name: str | None
    display_title: str
    head_branch: str | None
    head_sha: str
    event: str
    created_at: datetime
    html_url: str


class WorkflowRunPage(BaseModel):
    total_count: int
    workflow_runs: list[WorkflowRun]


class JobStep(BaseModel):
    name: str
    conclusion: str | None


class Job(BaseModel):
    id: int
    name: str
    conclusion: str | None
    html_url: str | None
    steps: list[JobStep] = []


class JobPage(BaseModel):
    total_count: int
    jobs: list[Job]


class GitHubClient:
    def __init__(
        self, token: str | None, *, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ai-build-fixer",
            "X-GitHub-Api-Version": API_VERSION,
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx2.AsyncClient(
            base_url=API_URL,
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
            # A redirect could lead to a repository outside the allowed list.
            follow_redirects=False,
            transport=transport,
        )
        # Logs are stored on another server. This second client never sends our token there.
        self._downloads = httpx2.AsyncClient(
            headers={"User-Agent": "ai-build-fixer"},
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=False,
            transport=transport,
        )

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        await self._downloads.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._downloads.__aexit__(exc_type, exc, traceback)
        await self._http.__aexit__(exc_type, exc, traceback)

    async def list_failed_runs(
        self, repository: str, *, branch: str | None, limit: int
    ) -> WorkflowRunPage:
        """Newest first. `repository` must come from the allowed list."""
        params: dict[str, str | int] = {"status": "failure", "per_page": limit}
        if branch is not None:
            params["branch"] = branch
        response = await self._get(f"/repos/{repository}/actions/runs", params)
        return _parse(WorkflowRunPage, response)

    async def list_jobs(self, repository: str, run_id: int) -> list[Job]:
        """All jobs of the newest attempt. `repository` must come from the allowed list."""
        jobs: list[Job] = []
        page_number = 1
        while True:
            response = await self._get(
                f"/repos/{repository}/actions/runs/{run_id}/jobs",
                {"filter": "latest", "per_page": PAGE_SIZE, "page": page_number},
            )
            page = _parse(JobPage, response)
            jobs += page.jobs
            if not page.jobs or len(jobs) >= page.total_count:
                return jobs
            page_number += 1

    async def download_job_log(self, repository: str, job_id: int) -> bytes:
        """The raw log. It can contain secrets. `repository` must come from the allowed list."""
        path = f"/repos/{repository}/actions/jobs/{job_id}/logs"
        async with _explain_network_errors(), self._http.stream("GET", path) as response:
            if response.status_code != httpx2.codes.FOUND:
                _require_ok(response)
                return await _read_log(response)
            address = response.headers.get("location", "")

        # GitHub answers with a short-lived address of the log on its storage server.
        if not address.startswith("https://"):
            raise GitHubError("GitHub sent an answer in a form we do not know.")
        async with _explain_network_errors(), self._downloads.stream("GET", address) as response:
            if response.status_code != httpx2.codes.OK:
                raise GitHubError(
                    f"Could not download the log (status {response.status_code}). Try again later."
                )
            return await _read_log(response)

    async def _get(self, path: str, params: Mapping[str, str | int]) -> httpx2.Response:
        async with _explain_network_errors():
            response = await self._http.get(path, params=params)
        _require_ok(response)
        return response


@asynccontextmanager
async def _explain_network_errors() -> AsyncIterator[None]:
    try:
        yield
    except httpx2.TimeoutException as error:
        raise GitHubError("GitHub did not answer in time. Try again later.") from error
    except httpx2.RequestError as error:
        raise GitHubError("Could not reach GitHub. Check the internet connection.") from error


def _parse[Model: BaseModel](model: type[Model], response: httpx2.Response) -> Model:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as error:
        raise GitHubError("GitHub sent an answer in a form we do not know.") from error


async def _read_log(response: httpx2.Response) -> bytes:
    log = bytearray()
    async for chunk in response.aiter_bytes():
        log += chunk
        if len(log) > MAX_LOG_BYTES:
            raise GitHubError(f"The log is larger than {MAX_LOG_BYTES // 1_000_000} MB.")
    return bytes(log)


def _require_ok(response: httpx2.Response) -> None:
    if response.status_code != httpx2.codes.OK:
        raise GitHubError(_explain(response))


def _explain(response: httpx2.Response) -> str:
    """Say in our own words what went wrong. GitHub's own text is not passed on."""
    status = response.status_code
    headers = response.headers
    if status == 429 or (
        status == 403 and (headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers)
    ):
        return "GitHub's request limit is used up. Try again later."
    if status == 401:
        return "GitHub refused the token. It may be wrong or expired. Check GITHUB_TOKEN."
    if status == 403:
        return "GITHUB_TOKEN is missing a permission that this tool needs."
    if status == 404:
        return "GitHub did not find this, or GITHUB_TOKEN has no access to it."
    if status == 410:
        return "GitHub has deleted this log. It keeps logs only for a limited time."
    if 300 <= status < 400:
        return "The repository was moved or renamed. Update ALLOWED_REPOSITORIES."
    if status >= 500:
        return f"GitHub has a problem right now (status {status}). Try again later."
    return f"GitHub refused the request (status {status})."
