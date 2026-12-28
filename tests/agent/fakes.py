"""Shared by the agent tests: a GitHub with our broken build, and a Groq with prepared answers."""

import base64
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import httpx2
from harness import DATA, REPOSITORY, Harness
from langchain_core.language_models import BaseChatModel
from langchain_groq import ChatGroq
from pydantic import SecretStr
from test_code import make_archive

from build_fixer.agent.config import AgentConfig, load_config
from build_fixer.agent.errors import AgentError
from build_fixer.agent.graph import Report, explain_build
from build_fixer.agent.tools import BuildTools

CONFIG = load_config(Path(__file__).parents[2] / "config" / "agent.toml")
RUN_ID = 52233996492
SHA = "c43c2710557dcdadf3a95e0b3459bf72c189bccf"
# The code of the broken build. The names end in .txt so that nobody runs or checks the files.
CODE = {
    path: (Path(__file__).parent / "data" / f"{Path(path).name}.txt").read_bytes()
    for path in (
        "src/sample_shop/pricing.py",
        "src/sample_shop/settings.py",
        "tests/test_pricing.py",
    )
}


def broken_build(
    *, title: str | None = None, message: str | None = None, extra_log: str | None = None
) -> Callable[[httpx2.Request], httpx2.Response]:
    """Answer like GitHub. extra_log is added to the output of the failed step."""
    runs = json.loads((DATA / "failed_runs.json").read_bytes())
    commit = json.loads((DATA / "commit.json").read_bytes())
    log = (DATA / "tests_job.log").read_text(encoding="utf-8-sig")
    if title is not None:
        runs["workflow_runs"][0]["display_title"] = title
    if message is not None:
        commit["commit"]["message"] = message
    if extra_log is not None:
        before, mark, after = log.rpartition("2026-12-28T05:45:25.9909037Z ##[error]")
        assert mark
        log = f"{before}{extra_log}\n{mark}{after}"

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix(f"/repos/{REPOSITORY}")
        file = path.removeprefix("/contents/")
        if path == "/actions/runs":
            return httpx2.Response(200, json=runs)
        if path == f"/actions/runs/{RUN_ID}/jobs":
            return httpx2.Response(200, content=(DATA / "jobs.json").read_bytes())
        if path.endswith("/logs"):
            return httpx2.Response(200, content=log.encode())
        if path == "/commits":
            return httpx2.Response(200, json=[{"sha": SHA}])
        if path == f"/commits/{SHA}":
            return httpx2.Response(200, json=commit)
        if path == f"/tarball/{SHA}":
            return httpx2.Response(200, content=make_archive(CODE))
        if file in CODE:
            content = base64.b64encode(CODE[file]).decode()
            return httpx2.Response(
                200, json={"type": "file", "encoding": "base64", "content": content}
            )
        return httpx2.Response(404)

    return answer


def look_up(*calls: tuple[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_{number}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for number, (name, arguments) in enumerate(calls)
        ],
    }


def say(content: str | dict[str, Any]) -> dict[str, Any]:
    text = content if isinstance(content, str) else json.dumps(content)
    return {"role": "assistant", "content": text}


NO_FIX = {"can_fix": False, "summary": "There is no fix.", "edits": []}


class FakeGroq:
    """Gives the prepared answers one after the other, and keeps the questions.

    After the last one, it says that it has no fix. So only tests about fixes must prepare one.
    """

    def __init__(self, *answers: dict[str, Any] | httpx.Response) -> None:
        self._answers = list(answers)
        self.questions: list[dict[str, Any]] = []
        self.model = ChatGroq(
            model="openai/gpt-oss-120b",
            api_key=SecretStr("test-value"),
            max_retries=0,
            http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(self._answer)),
        )

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.questions.append(json.loads(request.content))
        answer = self._answers.pop(0) if self._answers else say(NO_FIX)
        if isinstance(answer, httpx.Response):
            return answer
        reason = "tool_calls" if "tool_calls" in answer else "stop"
        return httpx.Response(
            200,
            json={
                "id": "1",
                "object": "chat.completion",
                "created": 0,
                "model": "openai/gpt-oss-120b",
                "choices": [{"index": 0, "finish_reason": reason, "message": answer}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100},
            },
        )


async def run_agent(
    github: Harness,
    model: BaseChatModel,
    *,
    config: AgentConfig = CONFIG,
    run_id: int | None = None,
) -> Report:
    problem: AgentError | None = None
    async with github.connect() as client:
        try:
            return await explain_build(config, model, BuildTools(client, REPOSITORY), run_id)
        except AgentError as error:
            # An error that leaves this block would be packed into a group by the MCP client.
            problem = error
    raise problem
