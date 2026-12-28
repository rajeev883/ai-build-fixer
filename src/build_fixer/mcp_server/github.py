"""A small read-only GitHub client. It only sends GET requests."""

from collections.abc import Mapping
from datetime import datetime
from types import TracebackType
from typing import Self

import httpx2
from pydantic import BaseModel, ValidationError

from build_fixer.mcp_server.errors import GitHubError

API_URL = "https://api.github.com"
API_VERSION = "2026-03-10"
REQUEST_TIMEOUT_SECONDS = 10.0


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

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._http.__aexit__(exc_type, exc, traceback)

    async def list_failed_runs(
        self, repository: str, *, branch: str | None, limit: int
    ) -> WorkflowRunPage:
        """Newest first. `repository` must come from the allowed list."""
        params: dict[str, str | int] = {"status": "failure", "per_page": limit}
        if branch is not None:
            params["branch"] = branch
        response = await self._get(f"/repos/{repository}/actions/runs", params)
        try:
            return WorkflowRunPage.model_validate_json(response.content)
        except ValidationError as error:
            raise GitHubError("GitHub sent an answer in a form we do not know.") from error

    async def _get(self, path: str, params: Mapping[str, str | int]) -> httpx2.Response:
        try:
            response = await self._http.get(path, params=params)
        except httpx2.TimeoutException as error:
            raise GitHubError("GitHub did not answer in time. Try again later.") from error
        except httpx2.RequestError as error:
            raise GitHubError("Could not reach GitHub. Check the internet connection.") from error
        if response.status_code != httpx2.codes.OK:
            raise GitHubError(_explain(response))
        return response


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
    if 300 <= status < 400:
        return "The repository was moved or renamed. Update ALLOWED_REPOSITORIES."
    if status >= 500:
        return f"GitHub has a problem right now (status {status}). Try again later."
    return f"GitHub refused the request (status {status})."
