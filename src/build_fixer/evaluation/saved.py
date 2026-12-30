"""The outside world for one broken build: its log is saved, and only the code is on GitHub.

The agent must not notice a difference. But we must notice when something outside does not work,
because then a bad result says nothing about the agent.
"""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import groq
import httpx2
from langchain_core.callbacks import AsyncCallbackHandler

from build_fixer.evaluation.builds import BrokenBuild
from build_fixer.mcp_server.audit import AuditLog, Outcome
from build_fixer.mcp_server.errors import GitHubError, GitHubUnavailableError
from build_fixer.mcp_server.github import (
    JSON_FORMAT,
    GitHubClient,
    Job,
    JobPage,
    WorkflowRun,
    WorkflowRunPage,
)
from build_fixer.sandbox.config import SandboxConfig
from build_fixer.sandbox.errors import SandboxError
from build_fixer.sandbox.sandbox import Sandbox, SandboxRun


class SavedBuildClient(GitHubClient):
    """Knows only one failed build. It reads the build from our files and the code from GitHub."""

    def __init__(
        self,
        build: BrokenBuild,
        token: str | None,
        problems: list[str],
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(token, transport=transport)
        self._build = build
        self._problems = problems

    async def list_failed_runs(
        self, repository: str, *, branch: str | None, limit: int
    ) -> WorkflowRunPage:
        run = WorkflowRun.model_validate_json((self._build.folder / "run.json").read_bytes())
        return WorkflowRunPage(total_count=1, workflow_runs=[run])

    async def list_jobs(self, repository: str, run_id: int) -> list[Job]:
        self._require_this_build(run_id == self._build.run_id)
        return JobPage.model_validate_json((self._build.folder / "jobs.json").read_bytes()).jobs

    async def download_job_log(self, repository: str, job_id: int) -> bytes:
        path = self._build.folder / f"{job_id}.log"
        self._require_this_build(path.exists())
        return path.read_bytes()

    @staticmethod
    def _require_this_build(is_this_build: bool) -> None:
        if not is_this_build:
            raise GitHubError("GitHub did not find this, or GITHUB_TOKEN has no access to it.")

    async def _get(
        self, path: str, params: Mapping[str, str | int], *, accept: str = JSON_FORMAT
    ) -> httpx2.Response:
        try:
            return await super()._get(path, params, accept=accept)
        except GitHubUnavailableError as error:
            self._problems.append(str(error))
            raise

    async def _download(self, path: str, *, max_bytes: int) -> bytes:
        try:
            return await super()._download(path, max_bytes=max_bytes)
        except GitHubUnavailableError as error:
            self._problems.append(str(error))
            raise


class WatchedSandbox(Sandbox):
    def __init__(self, config: SandboxConfig, problems: list[str]) -> None:
        super().__init__(config)
        self._problems = problems

    async def run_tests(self, archive: bytes) -> SandboxRun:
        try:
            return await super().run_tests(archive)
        except SandboxError as error:
            self._problems.append(str(error))
            raise


class WatchedAuditLog(AuditLog):
    def __init__(self, path: Path, problems: list[str]) -> None:
        super().__init__(path)
        self._problems = problems

    def record(
        self,
        *,
        tool: str,
        arguments: dict[str, Any],
        outcome: Outcome,
        duration_ms: int,
        error: str | None = None,
    ) -> None:
        super().record(
            tool=tool, arguments=arguments, outcome=outcome, duration_ms=duration_ms, error=error
        )
        if outcome in ("timeout", "crash"):
            self._problems.append(f"The tool {tool} did not finish ({outcome}).")


class RefusalWatcher(AsyncCallbackHandler):
    """Remembers why Groq refused a request. The agent itself says only "HTTP 400"."""

    def __init__(self) -> None:
        self.code = ""

    async def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self.code = ""
        if isinstance(error, groq.APIStatusError) and isinstance(error.body, dict):
            details = error.body.get("error")
            code = details.get("code") if isinstance(details, dict) else None
            # Only a short name. Groq's own text can repeat parts of the request.
            if isinstance(code, str) and re.fullmatch(r"[a-z0-9_]{1,60}", code):
                self.code = code
