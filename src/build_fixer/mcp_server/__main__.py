"""Start the MCP server: python -m build_fixer.mcp_server"""

import logging
import os
import sys

import anyio

from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.audit import AuditLog
from build_fixer.mcp_server.github import GitHubClient
from build_fixer.mcp_server.server import create_server
from build_fixer.mcp_server.settings import Settings, SettingsError, load_settings


async def serve(settings: Settings, audit_log: AuditLog) -> None:
    async with GitHubClient(settings.github_token) as github:
        server = create_server(
            github=github,
            allowed=AllowedRepositories(settings.allowed_repositories),
            audit_log=audit_log,
        )
        # The client talks to the server through standard input and output,
        # so nothing here may use print() without file=sys.stderr.
        await server.run_stdio_async()


def main() -> None:
    try:
        settings = load_settings(os.environ)
        audit_log = AuditLog(settings.audit_log_path)
    except SettingsError as error:
        sys.exit(f"Settings problem: {error}")
    except OSError as error:
        sys.exit(f"Cannot write the audit log: {error}")
    # At its normal level this library prints every address, also the private address of a log.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    print("MCP server started. Waiting for a client. Press Ctrl+C to stop.", file=sys.stderr)
    try:
        anyio.run(serve, settings, audit_log)
    except KeyboardInterrupt:
        print("MCP server stopped.", file=sys.stderr)


if __name__ == "__main__":
    main()
