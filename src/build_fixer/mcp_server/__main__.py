"""Start the MCP server: python -m build_fixer.mcp_server"""

import contextlib
import logging
import os
import sys

import anyio

from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.audit import AuditLog
from build_fixer.mcp_server.github import GitHubClient
from build_fixer.mcp_server.github_app import GitHubApp
from build_fixer.mcp_server.server import create_server
from build_fixer.mcp_server.settings import Settings, SettingsError, load_settings
from build_fixer.sandbox.config import load_sandbox_config
from build_fixer.sandbox.errors import SandboxConfigError
from build_fixer.sandbox.sandbox import Sandbox


def say(message: str) -> None:
    """Show a message in the terminal, if there is one.

    On Windows, a client can start us with a terminal that refuses every message.
    A message is not worth stopping for.
    """
    with contextlib.suppress(OSError):
        print(message, file=sys.stderr, flush=True)


async def serve(settings: Settings, sandbox: Sandbox, audit_log: AuditLog) -> None:
    app = None
    if settings.app_id and settings.app_private_key:
        app = GitHubApp(settings.app_id, settings.app_private_key)
    async with GitHubClient(settings.github_token) as github:
        server = create_server(
            github=github,
            app=app,
            allowed=AllowedRepositories(settings.allowed_repositories),
            sandbox=sandbox,
            audit_log=audit_log,
        )
        # The client talks to the server through standard input and output,
        # so nothing here may use print(). Use say() instead.
        await server.run_stdio_async()


def main() -> None:
    try:
        settings = load_settings(os.environ)
        sandbox = Sandbox(load_sandbox_config())
        audit_log = AuditLog(settings.audit_log_path)
    except (SettingsError, SandboxConfigError) as error:
        sys.exit(f"Settings problem: {error}")
    except OSError as error:
        sys.exit(f"Cannot write the audit log: {error}")
    # At its normal level this library prints every address, also the private address of a log.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    say("MCP server started. Waiting for a client. Press Ctrl+C to stop.")
    try:
        anyio.run(serve, settings, sandbox, audit_log)
    except KeyboardInterrupt:
        say("MCP server stopped.")


if __name__ == "__main__":
    main()
