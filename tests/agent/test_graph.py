"""Tests of the whole agent on the saved log of our broken build.

The MCP server, its client and the Groq library are real. Only GitHub and Groq are replaced by
fakes: the fake Groq gives answers that we wrote. So these tests prove that the steps work, and
not that a real model finds the cause.
"""

import base64
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from harness import DATA, REPOSITORY, Harness
from langchain_groq import ChatGroq
from pydantic import SecretStr

from build_fixer.agent.config import AgentConfig, load_config
from build_fixer.agent.errors import AgentError, LimitReachedError
from build_fixer.agent.graph import Report, explain_build
from build_fixer.agent.tools import BuildTools

pytestmark = pytest.mark.anyio

CONFIG = load_config(Path(__file__).parents[2] / "config" / "agent.toml")
RUN_ID = 52233996492
SHA = "c43c2710557dcdadf3a95e0b3459bf72c189bccf"
CODE = b"def make_quote():\n    if subtotal > settings.discount_from_paise:\n        ...\n"

GOOD = {
    "is_sure": True,
    "kind": "failed_test",
    "cause": "The discount starts only above the limit, because >= was changed to >.",
    "file": "src/sample_shop/pricing.py",
    "log_lines": ["E assert 0 == 10000"],
}
INVENTED = GOOD | {"log_lines": ["E assert 1 == 2, which is not in the log"]}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def github(tmp_path: Path) -> Harness:
    harness = Harness(tmp_path / "audit.jsonl")
    harness.answer = fake_github
    return harness


def fake_github(request: httpx2.Request) -> httpx2.Response:
    path = request.url.path.removeprefix(f"/repos/{REPOSITORY}")
    if path == "/actions/runs":
        return httpx2.Response(200, content=(DATA / "failed_runs.json").read_bytes())
    if path == f"/actions/runs/{RUN_ID}/jobs":
        return httpx2.Response(200, content=(DATA / "jobs.json").read_bytes())
    if path.endswith("/logs"):
        return httpx2.Response(200, content=(DATA / "tests_job.log").read_bytes())
    if path == "/commits":
        return httpx2.Response(200, json=[{"sha": SHA}])
    if path == f"/commits/{SHA}":
        return httpx2.Response(200, content=(DATA / "commit.json").read_bytes())
    if path == "/contents/src/sample_shop/pricing.py":
        content = base64.b64encode(CODE).decode()
        return httpx2.Response(200, json={"type": "file", "encoding": "base64", "content": content})
    return httpx2.Response(404)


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


class FakeGroq:
    """Gives the prepared answers one after the other, and keeps the questions."""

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
        answer = self._answers.pop(0)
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


async def run(
    github: Harness, groq: FakeGroq, *, config: AgentConfig = CONFIG, run_id: int | None = None
) -> Report:
    problem: AgentError | None = None
    async with github.connect() as client:
        try:
            return await explain_build(config, groq.model, BuildTools(client, REPOSITORY), run_id)
        except AgentError as error:
            # An error that leaves this block would be packed into a group by the MCP client.
            problem = error
    raise problem


async def test_explains_our_broken_build(github: Harness) -> None:
    groq = FakeGroq(
        look_up(("read_file", {"path": "src/sample_shop/pricing.py"})), say("ready"), say(GOOD)
    )

    report = await run(github, groq, run_id=RUN_ID)

    assert report.explanation is not None
    assert report.explanation.file == "src/sample_shop/pricing.py"
    # The report shows the real line, with its own spaces.
    assert report.log_lines == ["E       assert 0 == 10000"]
    assert report.problems == []
    assert report.usage.model_calls == 3
    assert report.usage.cost_usd == 3 * Decimal("0.000401")

    first, second, last = groq.questions
    facts = first["messages"][1]["content"]
    assert "E       assert 0 == 10000" in facts
    assert "+    if subtotal > settings.discount_from_paise:" in facts
    # Only the step that failed is shown, not the work before and after it.
    assert "Cleaning up orphan processes" not in facts
    assert "Downloading uv from" not in facts
    assert "2:     if subtotal > settings.discount_from_paise:" in second["messages"][-1]["content"]
    # The last question asks for the form. It repeats the code, but has no tools.
    assert last["response_format"]["json_schema"]["strict"] is True
    assert "tools" not in last
    assert "2:     if subtotal > settings.discount_from_paise:" in last["messages"][1]["content"]


async def test_the_form_follows_the_rules_of_strict_mode(github: Harness) -> None:
    """Groq refuses the form if a field may be missing or an extra field is allowed."""
    groq = FakeGroq(say("ready"), say(GOOD))
    await run(github, groq)

    form = groq.questions[-1]["response_format"]["json_schema"]["schema"]
    assert form["additionalProperties"] is False
    assert set(form["required"]) == set(form["properties"])


async def test_the_model_cannot_choose_the_repository_or_the_commit(github: Harness) -> None:
    groq = FakeGroq(
        look_up(
            ("read_file", {"path": "src/sample_shop/pricing.py", "ref": "x", "repository": "a/b"})
        ),
        say("ready"),
        say(GOOD),
    )

    await run(github, groq)

    offered = groq.questions[0]["tools"]
    assert {tool["function"]["name"] for tool in offered} == {"read_file", "search_code"}
    for tool in offered:
        assert not {"repository", "ref"} & set(tool["function"]["parameters"]["properties"])
    entry = github.audit_entries()[-1]
    assert entry["tool"] == "read_file"
    assert (entry["arguments"]["repository"], entry["arguments"]["ref"]) == (REPOSITORY, SHA)


async def test_answers_wrong_lookups_without_stopping(github: Harness) -> None:
    groq = FakeGroq(
        look_up(("merge_pull_request", {}), ("read_file", {"path": "missing.py"})),
        say("ready"),
        say(GOOD),
    )

    report = await run(github, groq)

    assert report.explanation is not None
    wrong_tool, wrong_file = groq.questions[1]["messages"][-2:]
    assert wrong_tool["content"] == "This tool does not exist."
    assert "did not find this" in wrong_file["content"]
    # The unknown tool never reached the server.
    assert "merge_pull_request" not in {entry["tool"] for entry in github.audit_entries()}


async def test_stops_looking_after_three_rounds(github: Harness) -> None:
    again = look_up(("read_file", {"path": "src/sample_shop/pricing.py"}))
    groq = FakeGroq(again, again, again, say(GOOD))

    report = await run(github, groq)

    assert report.usage.model_calls == 4


async def test_stops_looking_when_the_space_is_used(github: Harness) -> None:
    reading = CONFIG.reading.model_copy(update={"max_lookup_characters": 40})
    read = ("read_file", {"path": "src/sample_shop/pricing.py"})
    groq = FakeGroq(look_up(read, read), say(GOOD))

    report = await run(github, groq, config=CONFIG.model_copy(update={"reading": reading}))

    assert report.usage.model_calls == 2
    assert groq.questions[1]["messages"][1]["content"].count("<code>") == 1


async def test_asks_once_more_when_the_proof_is_invented(github: Harness) -> None:
    groq = FakeGroq(say("ready"), say(INVENTED), say(GOOD))

    report = await run(github, groq)

    assert report.explanation is not None
    assert "This line is not in the log" in groq.questions[2]["messages"][1]["content"]


@pytest.mark.parametrize(
    "bad",
    [
        say(INVENTED),
        say("no form at all"),
        httpx.Response(400, json={"error": {"code": "json_validate_failed", "message": "x"}}),
    ],
)
async def test_gives_no_cause_when_the_second_try_is_bad_too(
    github: Harness, bad: dict[str, Any] | httpx.Response
) -> None:
    report = await run(github, FakeGroq(say("ready"), bad, bad))

    assert report.explanation is None
    assert report.log_lines == []
    assert report.problems


async def test_reports_when_the_model_is_not_sure(github: Harness) -> None:
    unsure = GOOD | {"is_sure": False, "cause": "The log is cut.", "file": None, "log_lines": []}

    report = await run(github, FakeGroq(say("ready"), say(unsure)))

    assert report.explanation is not None
    assert report.explanation.is_sure is False
    assert report.problems == []


async def test_a_failed_lookup_request_does_not_stop_the_agent(github: Harness) -> None:
    broken = httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "x"}})

    report = await run(github, FakeGroq(broken, say(GOOD)))

    assert report.explanation is not None


async def test_the_limit_stops_the_agent(github: Harness) -> None:
    limits = CONFIG.limits.model_copy(update={"max_model_calls": 1})

    with pytest.raises(LimitReachedError, match="1 model calls"):
        await run(
            github,
            FakeGroq(say("ready"), say(GOOD)),
            config=CONFIG.model_copy(update={"limits": limits}),
        )


async def test_an_unknown_build_is_explained(github: Harness) -> None:
    with pytest.raises(AgentError, match="no failed build 1 "):
        await run(github, FakeGroq(), run_id=1)
