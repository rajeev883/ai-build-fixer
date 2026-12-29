"""Run the agent on the broken builds: python -m build_fixer.evaluation round-1"""

import argparse
import logging
import os
import sys
from functools import partial

import anyio

from build_fixer.agent.config import load_config
from build_fixer.agent.errors import AgentError
from build_fixer.agent.model import create_model
from build_fixer.evaluation.builds import EVALUATION_FOLDER, BrokenBuild, load_builds
from build_fixer.evaluation.errors import EvaluationError
from build_fixer.evaluation.results import ResultFile, agent_version
from build_fixer.evaluation.runner import REPOSITORY, run_one_build, run_round
from build_fixer.evaluation.summary import write_summary
from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.errors import RepositoryNotAllowedError
from build_fixer.mcp_server.settings import SettingsError, load_settings
from build_fixer.sandbox.config import load_sandbox_config
from build_fixer.sandbox.errors import SandboxError
from build_fixer.sandbox.sandbox import Sandbox


def read_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m build_fixer.evaluation",
        description="Run the agent on the broken builds. It changes nothing on GitHub. "
        "The same command continues a round that was stopped.",
    )
    parser.add_argument("round", help="a name for this round, such as round-1")
    parser.add_argument(
        "--show", action="store_true", help="only show the results, without asking the AI model"
    )
    parser.add_argument(
        "--hidden",
        action="store_true",
        help="use the 10 hidden builds too. Only for the final numbers",
    )
    return parser.parse_args()


async def run(builds: list[BrokenBuild], file: ResultFile) -> None:
    config = load_config()
    model = create_model(config.model, os.environ)
    settings = load_settings(os.environ)
    AllowedRepositories(settings.allowed_repositories).require(REPOSITORY)
    sandbox_config = load_sandbox_config()
    # Without the sandbox, no fix could be proven, and the round would be useless.
    await Sandbox(sandbox_config).require_image()
    version = agent_version()
    await run_round(
        builds,
        file,
        partial(
            run_one_build,
            config=config,
            model=model,
            sandbox_config=sandbox_config,
            token=settings.github_token,
            audit_path=settings.audit_log_path,
            version=version,
        ),
        version=version,
    )


def main() -> None:
    arguments = read_arguments()
    # A Windows terminal cannot show every character. Show a "?" and do not stop.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    # At their normal level these libraries print the address of every request.
    for library in ("httpx", "httpx2"):
        logging.getLogger(library).setLevel(logging.WARNING)
    problem = ""
    builds = [build for build in load_builds() if arguments.hidden or not build.hidden]
    try:
        file = ResultFile(EVALUATION_FOLDER / "results", arguments.round)
        if not arguments.show:
            try:
                anyio.run(run, builds, file)
            except KeyboardInterrupt:
                problem = "Somebody pressed Ctrl+C."
            except (
                EvaluationError,
                AgentError,
                SettingsError,
                SandboxError,
                RepositoryNotAllowedError,
            ) as error:
                problem = str(error)
        print(f"\n{write_summary(builds, file.load())}")
    except EvaluationError as error:
        sys.exit(f"Problem: {error}")
    if problem:
        sys.exit(
            f"\nStopped: {problem}\nFinished builds are saved. "
            "Run the same command again to continue."
        )


if __name__ == "__main__":
    main()
