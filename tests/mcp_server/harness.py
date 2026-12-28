"""Shared by the tool tests: the real MCP server and client, with a fake GitHub."""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx2
from mcp import Client
from mcp.types import CallToolResult, TextContent

from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.audit import AuditLog
from build_fixer.mcp_server.github import GitHubClient
from build_fixer.mcp_server.server import create_server

REPOSITORY = "rajeev883/build-fixer-sample-app"
# Selected fields of GitHub's real answers about our build broken on purpose.
DATA = Path(__file__).parent / "data"
FAILED_RUNS = (DATA / "failed_runs.json").read_bytes()

Answer = Callable[[httpx2.Request], httpx2.Response]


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

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[Client]:
        transport = httpx2.MockTransport(self._fake_github)
        async with GitHubClient("test-value", transport=transport) as github:
            server = create_server(
                github=github,
                allowed=AllowedRepositories([REPOSITORY]),
                audit_log=AuditLog(self.audit_path),
                timeout_seconds=self.timeout_seconds,
            )
            async with Client(server) as client:
                yield client

    async def call(self, tool: str, arguments: dict[str, Any]) -> CallToolResult:
        async with self.connect() as client:
            return await client.call_tool(tool, arguments)

    def audit_entries(self) -> list[dict[str, Any]]:
        lines = self.audit_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]


def text(result: CallToolResult) -> str:
    return "\n".join(part.text for part in result.content if isinstance(part, TextContent))
