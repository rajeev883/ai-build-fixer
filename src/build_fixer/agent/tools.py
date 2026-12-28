"""Connects the agent to the tools of the MCP server."""

from collections.abc import Mapping, Sequence
from typing import Any

from mcp import Client
from mcp.types import TextContent

from build_fixer.agent.errors import ToolFailedError


class BuildTools:
    """The tools of the MCP server, tied to one repository.

    The model never chooses the repository or the commit. They are left out of what it sees,
    and we fill them in ourselves, so a trick in a log cannot send the agent somewhere else.
    """

    def __init__(self, client: Client, repository: str) -> None:
        self._client = client
        self._repository = repository

    async def call(self, name: str, **arguments: Any) -> dict[str, Any]:
        result = await self._client.call_tool(name, arguments | {"repository": self._repository})
        if result.is_error or result.structured_content is None:
            text = " ".join(part.text for part in result.content if isinstance(part, TextContent))
            raise ToolFailedError(f"{name}: {text}")
        answer: dict[str, Any] = result.structured_content
        return answer

    async def describe(
        self, names: Sequence[str], hidden: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        """Describe some tools for the model, without the inputs that we fill in."""
        listed = {tool.name: tool for tool in (await self._client.list_tools()).tools}
        descriptions = []
        for name in names:
            schema = listed[name].input_schema
            left_out = {"repository", *hidden}
            descriptions.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": listed[name].description or "",
                        "parameters": schema
                        | {
                            "properties": {
                                key: value
                                for key, value in schema["properties"].items()
                                if key not in left_out
                            },
                            "required": [
                                key for key in schema.get("required", []) if key not in left_out
                            ],
                        },
                    },
                }
            )
        return descriptions
