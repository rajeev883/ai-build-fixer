"""The only code that can change something on GitHub. It opens pull requests, and nothing else.

There is no function here for merging, and none that writes to an existing branch.
"""

import base64
import secrets
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import jwt
from pydantic import BaseModel, Field, RootModel

from build_fixer.mcp_server.code import to_url_path
from build_fixer.mcp_server.errors import GitHubError
from build_fixer.mcp_server.github import (
    API_URL,
    API_VERSION,
    JSON_FORMAT,
    PAGE_SIZE,
    REQUEST_TIMEOUT_SECONDS,
    explain_network_errors,
    parse,
)

# The backend ignores failed builds of these branches, so the agent never fixes its own fix.
FIX_BRANCH_PREFIX = "build-fixer/"

# What the short-lived key may do. The App has no permission for workflow files, so GitHub
# itself refuses to change them.
PERMISSIONS = {"contents": "write", "pull_requests": "write"}


class Installation(BaseModel):
    id: int


class InstallationToken(BaseModel):
    # repr=False keeps the key out of error messages.
    token: str = Field(repr=False)


class PullRequestHead(BaseModel):
    ref: str


class PullRequest(BaseModel):
    number: int
    html_url: str
    head: PullRequestHead


class PullRequestList(RootModel[list[PullRequest]]):
    pass


class GitHubApp:
    def __init__(
        self,
        app_id: str,
        private_key: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._app_id = app_id
        self._private_key = private_key
        self._transport = transport

    async def open_pull_request(
        self,
        repository: str,
        *,
        run_id: int,
        base_branch: str,
        base_commit: str,
        path: str,
        old_file_sha: str,
        content: bytes,
        title: str,
        body: str,
    ) -> tuple[PullRequest, bool]:
        """Put one changed file on a new branch and ask to merge it into base_branch.

        `repository` must come from the allowed list. If this build already has a pull request,
        nothing changes. The second value is True if the pull request is new.
        """
        prefix = f"{FIX_BRANCH_PREFIX}run-{run_id}-"
        async with self._connect(repository) as http:
            existing = await self._send(
                http,
                "GET",
                f"/repos/{repository}/pulls",
                params={"state": "all", "base": base_branch, "per_page": PAGE_SIZE},
            )
            for pull_request in parse(PullRequestList, existing).root:
                if pull_request.head.ref.startswith(prefix):
                    return pull_request, False

            # The random end makes the name new, so no old branch is ever changed.
            branch = prefix + secrets.token_hex(4)
            await self._send(
                http,
                "POST",
                f"/repos/{repository}/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": base_commit},
            )
            await self._send(
                http,
                "PUT",
                f"/repos/{repository}/contents/{to_url_path(path)}",
                json={
                    "message": title,
                    "content": base64.b64encode(content).decode(),
                    # GitHub refuses the change if the file is not the one we know.
                    "sha": old_file_sha,
                    "branch": branch,
                },
            )
            created = await self._send(
                http,
                "POST",
                f"/repos/{repository}/pulls",
                json={"title": title, "body": body, "head": branch, "base": base_branch},
            )
            return parse(PullRequest, created), True

    @asynccontextmanager
    async def _connect(self, repository: str) -> AsyncIterator[httpx2.AsyncClient]:
        """A connection with a key for this one repository. The key is deleted at the end."""
        async with self._client(self._sign_in()) as http:
            answer = await self._send(http, "GET", f"/repos/{repository}/installation")
            installation = parse(Installation, answer)
            answer = await self._send(
                http,
                "POST",
                f"/app/installations/{installation.id}/access_tokens",
                json={
                    "repositories": [repository.partition("/")[2]],
                    "permissions": PERMISSIONS,
                },
            )
            token = parse(InstallationToken, answer).token
        async with self._client(token) as http:
            try:
                yield http
            finally:
                # If this fails, the key still ends by itself after one hour.
                try:
                    await http.delete("/installation/token")
                except httpx2.HTTPError:
                    pass

    def _sign_in(self) -> str:
        """Prove with the private key that we are the App. The proof is valid for 5 minutes."""
        now = int(time.time())
        # One minute in the past, because the clocks may differ a little.
        claims = {"iss": self._app_id, "iat": now - 60, "exp": now + 300}
        return jwt.encode(claims, self._private_key, algorithm="RS256")

    def _client(self, token: str) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            base_url=API_URL,
            headers={
                "Accept": JSON_FORMAT,
                "Authorization": f"Bearer {token}",
                "User-Agent": "ai-build-fixer",
                "X-GitHub-Api-Version": API_VERSION,
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=False,
            transport=self._transport,
        )

    @staticmethod
    async def _send(
        http: httpx2.AsyncClient,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx2.Response:
        async with explain_network_errors():
            response = await http.request(method, path, params=params, json=json)
        if not response.is_success:
            raise GitHubError(_explain(response.status_code, path))
        return response


def is_private_key(text: str) -> bool:
    try:
        jwt.encode({}, text, algorithm="RS256")
    except (ValueError, TypeError, jwt.PyJWTError):
        return False
    return True


def _explain(status: int, path: str) -> str:
    """Say in our own words what went wrong. GitHub's own text is not passed on."""
    if status == 401:
        return (
            "GitHub refused the App. Check GITHUB_APP_ID, the private key "
            "and the clock of this computer."
        )
    if status == 404 and path.endswith("/installation"):
        return "The GitHub App is not installed on this repository."
    if status in (403, 404) or path.endswith("/access_tokens"):
        return (
            "The GitHub App is missing a permission, or a request limit is reached. "
            "It needs Contents and Pull requests, both with write access."
        )
    if status in (409, 422):
        return "GitHub refused the change. The branch or the file may have changed."
    return f"GitHub could not open the pull request (status {status}). Try again later."
