"""Runs the agent for one build. The command and the worker both start here."""

from collections.abc import Mapping
from dataclasses import replace

from langchain_core.language_models import BaseChatModel

from build_fixer.agent.config import AgentConfig
from build_fixer.agent.connection import open_tools
from build_fixer.agent.errors import ToolFailedError
from build_fixer.agent.graph import Report, explain_build
from build_fixer.agent.tools import BuildTools


async def run_agent(
    config: AgentConfig,
    model: BaseChatModel,
    environment: Mapping[str, str],
    repository: str,
    run_id: int | None,
    may_open_pull_request: bool = False,
) -> Report:
    """Start an MCP server, explain the build and stop the server again."""
    async with open_tools(environment, repository) as tools:
        report = await explain_build(config, model, tools, run_id)
        return await open_pull_request(report, tools) if may_open_pull_request else report


async def open_pull_request(report: Report, tools: BuildTools) -> Report:
    """Open a pull request if the tests have proven the fix.

    Only this code calls the tool. The AI model does not know that it exists.
    """
    explanation = report.explanation
    if explanation is None or explanation.file is None or report.fix is None:
        return replace(report, no_pull_request_reason="There is no fix.")
    if report.not_tested_reason:
        return replace(report, no_pull_request_reason="The fix is not tested.")
    try:
        answer = await tools.call(
            "open_fix_pull_request",
            run_id=report.run_id,
            changed_file={"path": explanation.file, "text": report.fixed_text},
            cause=explanation.cause[:2000],
            summary=report.fix.summary[:2000],
            log_lines=[line[:1000] for line in report.log_lines[:20]],
            tests_before=report.tests_before[:200],
            tests_after=report.tests_after[:200],
        )
    except ToolFailedError as error:
        # The report is still useful, so this must not lose it.
        return replace(report, no_pull_request_reason=str(error))
    return replace(report, pull_request_url=answer["url"])
