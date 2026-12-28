"""Explain a failed build and suggest a fix: python -m build_fixer.agent"""

import argparse
import logging
import os
import sys

import anyio
from mcp.shared.exceptions import MCPError

from build_fixer.agent.config import load_config
from build_fixer.agent.connection import first_error
from build_fixer.agent.errors import AgentError
from build_fixer.agent.model import create_model
from build_fixer.agent.report import write_report
from build_fixer.agent.run import run_agent
from build_fixer.mcp_server.settings import SettingsError, load_settings


def read_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m build_fixer.agent",
        description="Explain why a build failed and suggest a fix. It changes nothing.",
    )
    parser.add_argument(
        "run_id",
        nargs="?",
        type=int,
        help="the number after /runs/ in the address of the build (default: newest failed build)",
    )
    parser.add_argument(
        "--repository", help="owner/name (default: the first one in ALLOWED_REPOSITORIES)"
    )
    return parser.parse_args()


def main() -> None:
    arguments = read_arguments()
    # A Windows terminal cannot show every character. Show a "?" and do not stop.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    # At its normal level this library prints the address of every request.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        config = load_config()
        model = create_model(config.model, os.environ)
        repository = arguments.repository or load_settings(os.environ).allowed_repositories[0]
        print(f"Reading a failed build of {repository}. This can take a few minutes.", flush=True)
        report = anyio.run(run_agent, config, model, os.environ, repository, arguments.run_id)
    except KeyboardInterrupt:
        sys.exit("Stopped.")
    except Exception as error:
        cause = first_error(error)
        if isinstance(cause, AgentError | SettingsError | MCPError):
            sys.exit(f"Problem: {cause}")
        raise
    print()
    print(write_report(report))


if __name__ == "__main__":
    main()
