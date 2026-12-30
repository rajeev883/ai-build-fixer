"""Gives the agent one broken build after the other and saves each result at once."""

import time
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path

import anyio
from langchain_core.language_models import BaseChatModel
from mcp import Client

from build_fixer.agent.config import AgentConfig
from build_fixer.agent.connection import first_error
from build_fixer.agent.errors import AgentError, LimitReachedError, ModelError
from build_fixer.agent.graph import explain_build
from build_fixer.agent.tools import BuildTools
from build_fixer.evaluation.builds import BrokenBuild
from build_fixer.evaluation.errors import EvaluationError
from build_fixer.evaluation.results import BuildResult, ResultFile, to_result
from build_fixer.evaluation.saved import (
    RefusalWatcher,
    SavedBuildClient,
    WatchedAuditLog,
    WatchedSandbox,
)
from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.server import create_server
from build_fixer.sandbox.config import SandboxConfig

REPOSITORY = "rajeev883/build-fixer-sample-app"
# Groq's free plan counts tokens for each minute, so every build starts with a new minute.
PAUSE_SECONDS = 60.0
# Groq says this when the model wrote something that is no answer. That is the model's mistake.
UNREADABLE_ANSWER = "output_parse_failed"
# The worker of the backend also gives a build two tries.
MAX_TRIES = 2


class _UnreadableAnswerError(Exception):
    """The model wrote something that Groq could not read, and the agent stopped."""

    def __init__(self, result: BuildResult) -> None:
        super().__init__("The model wrote an answer that Groq could not read.")
        # What the agent has until then
        self.result = result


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
    pause_seconds: float = PAUSE_SECONDS,
) -> BuildResult:
    """Let the agent work on one build. It cannot open a pull request, because it gets no App.

    If the model writes something unreadable, the agent gets one more try. The result says so.
    """
    stopped = 0
    while True:
        try:
            result = await _try_build(
                build,
                config=config,
                model=model,
                sandbox_config=sandbox_config,
                token=token,
                audit_path=audit_path,
                version=version,
            )
        except _UnreadableAnswerError as error:
            stopped += 1
            if stopped < MAX_TRIES:
                print("unreadable answer, one more try ...", end=" ", flush=True)
                await anyio.sleep(pause_seconds)
                continue
            result = error.result
        return result.model_copy(update={"stopped_tries": stopped})


async def _try_build(
    build: BrokenBuild,
    *,
    config: AgentConfig,
    model: BaseChatModel,
    sandbox_config: SandboxConfig,
    token: str | None,
    audit_path: Path,
    version: str,
) -> BuildResult:
    problems: list[str] = []
    refusal = RefusalWatcher()
    model = model.model_copy(update={"callbacks": [refusal]})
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
        stopped = BuildResult(
            build_id=build.id,
            model=config.model.name,
            agent_version=version,
            seconds=round(time.monotonic() - start, 1),
            problems=[str(cause)],
        )
        if isinstance(cause, LimitReachedError):
            # The agent used too much. That is a real result.
            return stopped
        if isinstance(cause, ModelError) and not problems:
            if refusal.code == UNREADABLE_ANSWER:
                raise _UnreadableAnswerError(stopped) from error
            raise EvaluationError(_with_reason(str(cause), refusal.code)) from error
        if isinstance(cause, AgentError):
            raise EvaluationError((problems or [str(cause)])[0]) from error
        raise
    if problems:
        raise EvaluationError(problems[0])
    result = to_result(
        build.id,
        report,
        model=config.model.name,
        agent_version=version,
        seconds=time.monotonic() - start,
    )
    if report.model_problem:
        # The agent has the cause, but the model could not be used for the fix.
        if refusal.code == UNREADABLE_ANSWER:
            raise _UnreadableAnswerError(result)
        raise EvaluationError(_with_reason(report.model_problem, refusal.code))
    return result


def _with_reason(problem: str, code: str) -> str:
    return f"{problem} Groq's reason: {code}" if code else problem
