"""Starts the server as a separate program, the way an MCP client does it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

COMMAND = ["-m", "build_fixer.mcp_server"]


@pytest.mark.anyio
async def test_a_client_can_start_the_server(tmp_path: Path) -> None:
    settings = {
        "ALLOWED_REPOSITORIES": "octo/shop",
        "AUDIT_LOG_PATH": str(tmp_path / "audit.jsonl"),
    }
    server = StdioServerParameters(
        command=sys.executable, args=COMMAND, env=dict(os.environ) | settings
    )

    async with Client(stdio_client(server)) as client:
        tools = {tool.name for tool in (await client.list_tools()).tools}
        refused = await client.call_tool("list_failed_runs", {"repository": "someone/else"})

    assert tools == {
        "list_failed_runs",
        "get_run_logs",
        "read_file",
        "search_code",
        "get_recent_changes",
        "run_tests_in_sandbox",
        "open_fix_pull_request",
    }
    assert refused.is_error


def test_a_missing_setting_is_explained() -> None:
    environment = dict(os.environ) | {"ALLOWED_REPOSITORIES": ""}

    result = subprocess.run(  # noqa: S603
        [sys.executable, *COMMAND], env=environment, capture_output=True, text=True, timeout=60
    )

    assert result.returncode == 1
    assert "Settings problem: ALLOWED_REPOSITORIES is empty" in result.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="/dev/full exists only on Linux")
@pytest.mark.anyio
async def test_works_when_nothing_can_be_written_to_the_terminal(tmp_path: Path) -> None:
    """This happens on Windows in Git Bash inside VS Code. There the server stopped at the start."""
    settings = {
        "ALLOWED_REPOSITORIES": "octo/shop",
        "AUDIT_LOG_PATH": str(tmp_path / "audit.jsonl"),
    }
    server = StdioServerParameters(
        command=sys.executable, args=COMMAND, env=dict(os.environ) | settings
    )

    # Every write to /dev/full fails.
    with open("/dev/full", "w") as broken_terminal:
        async with Client(stdio_client(server, errlog=broken_terminal)) as client:
            refused = await client.call_tool("list_failed_runs", {"repository": "someone/else"})

    assert refused.is_error
