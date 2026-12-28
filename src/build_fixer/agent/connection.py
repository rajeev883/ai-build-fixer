"""Starts the MCP server as a separate program and connects the agent to it."""

import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from build_fixer.agent.tools import BuildTools

# The server gets only the settings it needs. The key for the AI model is not one of them.
# The last ones are needed on computers that reach the internet through a proxy.
SERVER_SETTINGS = (
    "ALLOWED_REPOSITORIES",
    "GITHUB_TOKEN",
    "AUDIT_LOG_PATH",
    "GITHUB_APP_ID",
    "GITHUB_APP_PRIVATE_KEY_PATH",
    "HTTPS_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
)


@asynccontextmanager
async def open_tools(environment: Mapping[str, str], repository: str) -> AsyncIterator[BuildTools]:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "build_fixer.mcp_server"],
        # The MCP client adds what every program needs, such as PATH.
        env={name: environment[name] for name in SERVER_SETTINGS if name in environment},
    )
    async with Client(stdio_client(server)) as client:
        yield BuildTools(client, repository)


def first_error(error: BaseException) -> BaseException:
    """The MCP client packs an error into groups. Unpack the error itself."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error
