"""Try every tool of the MCP server on the real GitHub.

Run it in the project folder, after you fill in .env:

    python -m uv run --env-file .env python scripts/live_check.py

It uses the first repository in ALLOWED_REPOSITORIES, which needs at least one failed run.
Add --sandbox at the end to also run the tests of that repository in Docker, two times:
with the code of the newest failed run, and with the default branch.
It only reads. The normal tests do not need it: they use a fake GitHub.
"""

import os
import sys
from functools import partial
from typing import Any

import anyio
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import MCPError
from mcp.types import TextContent

from build_fixer.mcp_server.settings import SettingsError, load_settings


class CheckError(Exception):
    """A tool did not do what it should."""


async def call(client: Client, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    if result.is_error or result.structured_content is None:
        text = " ".join(part.text for part in result.content if isinstance(part, TextContent))
        raise CheckError(f"{tool}: {text}")
    answer: dict[str, Any] = result.structured_content
    return answer


async def check_sandbox(client: Client, repository: str, broken_commit: str) -> None:
    base = {"repository": repository}
    print("Running the tests in the sandbox, two times. This can take a few minutes.")
    for name, arguments, expected in (
        ("the broken build", base | {"ref": broken_commit}, "failed"),
        ("the default branch", base, "passed"),
    ):
        result = await call(client, "run_tests_in_sandbox", arguments)
        if (result["step"], result["outcome"]) != ("tests", expected):
            raise CheckError(
                f"run_tests_in_sandbox: {name} should have {expected}, but the step "
                f"{result['step']} ended with {result['outcome']}.\n{result['output']}"
            )
        last_line = result["output"].splitlines()[-1].strip("= ")
        print(f"OK  run_tests_in_sandbox: {name} {expected}, as it should: {last_line}")


async def check(repository: str, *, with_sandbox: bool) -> None:
    # The server runs as a separate program, exactly as an MCP client would start it.
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "build_fixer.mcp_server"], env=dict(os.environ)
    )
    async with Client(stdio_client(server)) as client:
        base = {"repository": repository}

        found = await call(client, "list_failed_runs", base)
        if not found["runs"]:
            raise CheckError(f"list_failed_runs: {repository} has no failed runs to read.")
        run = found["runs"][0]
        print(f"OK  list_failed_runs: {found['total_failed']} failed, newest: {run['title']}")

        logs = await call(client, "get_run_logs", base | {"run_id": run["run_id"]})
        for job in logs["failed_jobs"]:
            print(f"OK  get_run_logs: job {job['name']}, {job['total_lines']} lines")

        at_commit = base | {"ref": run["commit_sha"]}
        folder = await call(client, "read_file", at_commit | {"path": ""})
        print(f"OK  read_file: {folder['total_lines']} files and folders at the top")

        search = await call(client, "search_code", at_commit | {"text": "import"})
        print(f"OK  search_code: {search['total_matches']} lines contain 'import'")

        recent = await call(client, "get_recent_changes", at_commit | {"limit": 1})
        paths = [file["path"] for file in recent["changes"][0]["files"]]
        print(f"OK  get_recent_changes: last commit changed {', '.join(paths)}")

        refused = await client.call_tool("list_failed_runs", {"repository": "octocat/hello-world"})
        if not refused.is_error:
            raise CheckError("A repository outside the allowed list was not refused.")
        print("OK  A repository outside the allowed list was refused")

        if with_sandbox:
            await check_sandbox(client, repository, run["commit_sha"])


def first_error(error: BaseException) -> BaseException:
    """The MCP client packs an error into groups. Unpack the error itself."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


def main() -> None:
    try:
        settings = load_settings(os.environ)
    except SettingsError as error:
        sys.exit(f"Settings problem: {error}")
    print(f"Token: {'found' if settings.github_token else 'not set'}")
    try:
        anyio.run(
            partial(
                check, settings.allowed_repositories[0], with_sandbox="--sandbox" in sys.argv[1:]
            )
        )
    except* (CheckError, MCPError) as group:
        sys.exit(f"FAILED  {first_error(group)}")
    print("All tools work.")


if __name__ == "__main__":
    main()
