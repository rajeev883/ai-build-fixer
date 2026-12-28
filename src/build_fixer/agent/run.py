"""Runs the agent for one build. The command and the worker both start here."""

from collections.abc import Mapping

from langchain_core.language_models import BaseChatModel

from build_fixer.agent.config import AgentConfig
from build_fixer.agent.connection import open_tools
from build_fixer.agent.graph import Report, explain_build


async def run_agent(
    config: AgentConfig,
    model: BaseChatModel,
    environment: Mapping[str, str],
    repository: str,
    run_id: int | None,
) -> Report:
    """Start an MCP server, explain the build and stop the server again."""
    async with open_tools(environment, repository) as tools:
        return await explain_build(config, model, tools, run_id)
