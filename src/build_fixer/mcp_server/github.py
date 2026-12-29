"""A small read-only GitHub client. It only sends GET requests.

github_app.py is the one that writes.
"""

import base64
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from types import TracebackType
from typing import Self

import httpx2
from pydantic import BaseModel, Field, RootModel, ValidationError

from build_fixer.mcp_server.code import to_url_path
from build_fixer.mcp_server.errors import GitHubError, GitHubUnavailableError

API_URL = "https://api.github.com"
API_VERSION = "2026-03-10"
REQUEST_TIMEOUT_SECONDS = 10.0
PAGE_SIZE = 100
JSON_FORMAT = "application/vnd.github+json"
MAX_LOG_BYTES = 10_000_000
MAX_ARCHIVE_BYTES = 20_000_000


class SourceRepository(BaseModel):
    full_name: str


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
    conclusion: str | None = None
    # Where the code comes from. It is empty if that repository was deleted.
    head_repository: SourceRepository | None = None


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


class ContentEntry(BaseModel):
    name: str
    type: str


class Content(BaseModel):
    """A file or a folder. A file has content, a folder has entries."""

    type: str
    sha: str = ""
    encoding: str | None = None
    content: str | None = None
    entries: list[ContentEntry] = []


class Branch(BaseModel):
    commit: "CommitListItem"


class CommitListItem(BaseModel):
    # The SHA goes into the next web address, so it must really be one.
    sha: str = Field(pattern=r"^[0-9a-f]{40,64}$")


class CommitList(RootModel[list[CommitListItem]]):
    pass


class Committer(BaseModel):
    date: datetime


class CommitText(BaseModel):
    message: str
    committer: Committer


class CommitFile(BaseModel):
    filename: str
    status: str
    additions: int
    deletions: int
    patch: str | None = None


class CommitDetails(BaseModel):
    sha: str
    commit: CommitText
    files: list[CommitFile] = []


class GitHubClient:
    def __init__(
        self, token: str | None, *, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        headers = {
            "Accept": JSON_FORMAT,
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
        # Logs and archives are stored on other servers.
        # This second client never sends our token there.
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
        return parse(WorkflowRunPage, response)

    async def get_run(self, repository: str, run_id: int) -> WorkflowRun:
        """One run. `repository` must come from the allowed list."""
        return parse(WorkflowRun, await self._get(f"/repos/{repository}/actions/runs/{run_id}", {}))

    async def newest_commit(self, repository: str, branch: str) -> str:
        """The commit a branch points to now. `repository` must come from the allowed list."""
        response = await self._get(f"/repos/{repository}/branches/{to_url_path(branch)}", {})
        return parse(Branch, response).commit.sha

    async def list_jobs(self, repository: str, run_id: int) -> list[Job]:
        """All jobs of the newest attempt. `repository` must come from the allowed list."""
        jobs: list[Job] = []
        page_number = 1
        while True:
            response = await self._get(
                f"/repos/{repository}/actions/runs/{run_id}/jobs",
                {"filter": "latest", "per_page": PAGE_SIZE, "page": page_number},
            )
            page = parse(JobPage, response)
            jobs += page.jobs
            if not page.jobs or len(jobs) >= page.total_count:
                return jobs
            page_number += 1

    async def download_job_log(self, repository: str, job_id: int) -> bytes:
        """The raw log. It can contain secrets. `repository` must come from the allowed list."""
        path = f"/repos/{repository}/actions/jobs/{job_id}/logs"
        return await self._download(path, max_bytes=MAX_LOG_BYTES)

    async def download_archive(self, repository: str, *, ref: str | None) -> bytes:
        """All files at this ref, as a .tar.gz. `repository` must come from the allowed list."""
        path = f"/repos/{repository}/tarball"
        if ref is not None:
            path += "/" + to_url_path(ref)
        return await self._download(path, max_bytes=MAX_ARCHIVE_BYTES)

    async def read_file(self, repository: str, path: str, *, ref: str | None) -> str:
        """The text of a file, or a list of names for a folder.

        `repository` must come from the allowed list.
        """
        url_path = f"/repos/{repository}/contents"
        if path:
            url_path += "/" + to_url_path(path)
        response = await self._get(
            url_path,
            {} if ref is None else {"ref": ref},
            # With this format, GitHub describes files and folders in the same way.
            accept="application/vnd.github.object+json",
        )
        content = parse(Content, response)
        if content.type == "dir":
            names = [
                f"{entry.name}/" if entry.type == "dir" else entry.name for entry in content.entries
            ]
            return "\n".join(names)
        if content.type != "file" or content.content is None:
            raise GitHubError("This is not a file or a folder.")
        if content.encoding != "base64":
            raise GitHubError("This file is larger than 1 MB, so it cannot be read.")
        raw = base64.b64decode(content.content)
        if b"\0" in raw:
            raise GitHubError("This is not a text file.")
        return raw.decode("utf-8", errors="replace")

    async def read_original(self, repository: str, path: str, *, ref: str) -> tuple[str, bytes]:
        """GitHub's ID of a file and its exact bytes. `repository` must be from the allowed list."""
        response = await self._get(
            f"/repos/{repository}/contents/{to_url_path(path)}",
            {"ref": ref},
            accept="application/vnd.github.object+json",
        )
        content = parse(Content, response)
        if content.type != "file" or content.content is None or content.encoding != "base64":
            raise GitHubError("This is not a file that can be changed.")
        return content.sha, base64.b64decode(content.content)

    async def list_commits(
        self, repository: str, *, ref: str | None, limit: int
    ) -> list[CommitDetails]:
        """Newest first, with the changed files. `repository` must come from the allowed list."""
        params: dict[str, str | int] = {"per_page": limit}
        if ref is not None:
            params["sha"] = ref
        response = await self._get(f"/repos/{repository}/commits", params)
        # The list has no changed files, so each commit needs a request of its own.
        return [
            parse(CommitDetails, await self._get(f"/repos/{repository}/commits/{commit.sha}", {}))
            for commit in parse(CommitList, response).root
        ]

    async def _download(self, path: str, *, max_bytes: int) -> bytes:
        async with explain_network_errors(), self._http.stream("GET", path) as response:
            if response.status_code != httpx2.codes.FOUND:
                _require_ok(response)
                return await _read_limited(response, max_bytes)
            address = response.headers.get("location", "")

        # GitHub answers with a short-lived address on the server that stores the data.
        if not address.startswith("https://"):
            raise GitHubError("GitHub sent an answer in a form we do not know.")
        async with explain_network_errors(), self._downloads.stream("GET", address) as response:
            if response.status_code == httpx2.codes.NOT_FOUND:
                raise GitHubError(_explain(response))
            if response.status_code != httpx2.codes.OK:
                raise GitHubUnavailableError(
                    f"The download failed (status {response.status_code}). Try again later."
                )
            return await _read_limited(response, max_bytes)

    async def _get(
        self, path: str, params: Mapping[str, str | int], *, accept: str = JSON_FORMAT
    ) -> httpx2.Response:
        async with explain_network_errors():
            response = await self._http.get(path, params=params, headers={"Accept": accept})
        _require_ok(response)
        return response


@asynccontextmanager
async def explain_network_errors() -> AsyncIterator[None]:
    try:
        yield
    except httpx2.TimeoutException as error:
        raise GitHubUnavailableError("GitHub did not answer in time. Try again later.") from error
    except httpx2.RequestError as error:
        raise GitHubUnavailableError(
            "Could not reach GitHub. Check the internet connection."
        ) from error


def parse[Model: BaseModel](model: type[Model], response: httpx2.Response) -> Model:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as error:
        raise GitHubError("GitHub sent an answer in a form we do not know.") from error


async def _read_limited(response: httpx2.Response, max_bytes: int) -> bytes:
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > max_bytes:
            raise GitHubError(f"The download is larger than {max_bytes / 1_000_000:g} MB.")
    return bytes(data)


def _require_ok(response: httpx2.Response) -> None:
    if response.status_code in (httpx2.codes.NOT_FOUND, httpx2.codes.GONE):
        raise GitHubError(_explain(response))
    if response.status_code != httpx2.codes.OK:
        raise GitHubUnavailableError(_explain(response))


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
        return "GITHUB_TOKEN is not set, or it is missing a permission that this tool needs."
    if status == 404:
        return "GitHub did not find this, or GITHUB_TOKEN has no access to it."
    if status == 410:
        return "GitHub has deleted this log. It keeps logs only for a limited time."
    if 300 <= status < 400:
        return "The repository was moved or renamed. Update ALLOWED_REPOSITORIES."
    if status >= 500:
        return f"GitHub has a problem right now (status {status}). Try again later."
    return f"GitHub refused the request (status {status})."
