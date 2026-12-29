"""Gives the agent one broken build after the other and saves each result at once."""

import time
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path

import anyio
from langchain_core.language_models import BaseChatModel
from mcp import Client

from build_fixer.agent.config import AgentConfig
from build_fixer.agent.connection import first_error
from build_fixer.agent.errors import AgentError, LimitReachedError
from build_fixer.agent.graph import explain_build
from build_fixer.agent.tools import BuildTools
from build_fixer.evaluation.builds import BrokenBuild
from build_fixer.evaluation.errors import EvaluationError
from build_fixer.evaluation.results import BuildResult, ResultFile, to_result
from build_fixer.evaluation.saved import SavedBuildClient, WatchedAuditLog, WatchedSandbox
from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.server import create_server
from build_fixer.sandbox.config import SandboxConfig

REPOSITORY = "rajeev883/build-fixer-sample-app"
# Groq's free plan counts tokens for each minute, so every build starts with a new minute.
PAUSE_SECONDS = 60.0

RunBuild = Callable[[BrokenBuild], Awaitable[BuildResult]]


async def run_round(
    builds: Sequence[BrokenBuild],
    file: ResultFile,
    run_build: RunBuild,
    *,
    version: str,
    pause_seconds: float = PAUSE_SECONDS,
) -> None:
    """Run the builds that have no result yet. A build that is stopped in the middle runs again."""
    results = file.load()
    if any(result.agent_version != version for result in results):
        raise EvaluationError(
            f"The agent has changed since {file.path.name} was started. "
            "One round must measure one agent, so use a new name for the round."
        )
    done = {result.build_id for result in results}
    waiting = [build for build in builds if build.id not in done]
    for number, build in enumerate(waiting):
        if number > 0:
            await anyio.sleep(pause_seconds)
        print(f"Build {build.id:02d} ({number + 1} of {len(waiting)}) ...", end=" ", flush=True)
        result = await run_build(build)
        file.add(result)
        print(f"saved after {result.seconds:.0f} seconds.", flush=True)


async def run_one_build(
    build: BrokenBuild,
    *,
    config: AgentConfig,
    model: BaseChatModel,
    sandbox_config: SandboxConfig,
    token: str | None,
    audit_path: Path,
    version: str,
) -> BuildResult:
    """Let the agent work on one build. It cannot open a pull request, because it gets no App."""
    problems: list[str] = []
    start = time.monotonic()
    try:
        async with SavedBuildClient(build, token, problems) as github:
            server = create_server(
                github=github,
                allowed=AllowedRepositories([REPOSITORY]),
                sandbox=WatchedSandbox(sandbox_config, problems),
                audit_log=WatchedAuditLog(audit_path, problems),
            )
            async with Client(server) as client:
                report = await explain_build(
                    config, model, BuildTools(client, REPOSITORY), build.run_id
                )
    except Exception as error:
        cause = first_error(error)
        if isinstance(cause, LimitReachedError):
            # The agent used too much. That is a real result.
            return BuildResult(
                build_id=build.id,
                model=config.model.name,
                agent_version=version,
                seconds=round(time.monotonic() - start, 1),
                problems=[str(cause)],
            )
        if isinstance(cause, AgentError):
            raise EvaluationError((problems or [str(cause)])[0]) from error
        raise
    if report.model_problem:
        problems.append(report.model_problem)
    if problems:
        raise EvaluationError(problems[0])
    return to_result(
        build.id,
        report,
        model=config.model.name,
        agent_version=version,
        seconds=time.monotonic() - start,
    )
