"""A round with the real MCP server and saved logs, but a fake GitHub, model and sandbox."""

import base64
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from fakes import CONFIG, FakeGroq, look_up, say
from harness import SANDBOX_CONFIG
from samples import BUILDS, TO_FIX, result

from build_fixer.evaluation import runner
from build_fixer.evaluation.builds import BrokenBuild
from build_fixer.evaluation.errors import EvaluationError
from build_fixer.evaluation.results import BuildResult, ResultFile
from build_fixer.evaluation.runner import run_one_build, run_round
from build_fixer.evaluation.saved import SavedBuildClient
from build_fixer.sandbox.config import load_sandbox_config
from build_fixer.sandbox.errors import SandboxError
from build_fixer.sandbox.sandbox import Sandbox, SandboxRun

pytestmark = pytest.mark.anyio

LINE = "FAILED tests/test_pricing.py::test_small_order_gets_no_discount - assert 17999 == 18000"
CODE = "def percent_of(amount_paise, percent):\n    return amount_paise * percent // 100\n"
EXPLANATION = {
    "is_sure": True,
    "kind": "failed_test",
    "cause": "percent_of rounds down.",
    "file": TO_FIX.file,
    "log_lines": [LINE],
}
FIX = {
    "can_fix": True,
    "summary": "Round to the nearest paisa.",
    "edits": [
        {
            "old_text": "    return amount_paise * percent // 100",
            "new_text": "    return (amount_paise * percent + 50) // 100",
        }
    ],
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def fake_github(request: httpx2.Request) -> httpx2.Response:
    """Only the code comes from GitHub. The log must come from our files."""
    path = request.url.path
    assert "/actions/" not in path
    if path.endswith("/commits"):
        return httpx2.Response(200, json=[])
    if "/tarball/" in path:
        return httpx2.Response(200, content=b"")
    text = f"{CODE}\n# {TO_FIX.file}"
    return httpx2.Response(
        200,
        json={
            "type": "file",
            "encoding": "base64",
            "content": base64.b64encode(text.encode()).decode(),
        },
    )


class Setup:
    """What the fakes answer. A test changes only what it is about."""

    def __init__(self, audit_path: Path) -> None:
        self.github = fake_github
        self.runs: list[SandboxRun | SandboxError] = []
        self.audit_path = audit_path

    async def run(self, groq: FakeGroq) -> BuildResult:
        return await run_one_build(
            TO_FIX,
            config=CONFIG,
            model=groq.model,
            sandbox_config=load_sandbox_config(SANDBOX_CONFIG),
            token="test-value",  # noqa: S106 - not a real token
            audit_path=self.audit_path,
            version="v1",
            pause_seconds=0,
        )


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    setup = Setup(tmp_path / "audit.jsonl")
    transport = httpx2.MockTransport(lambda request: setup.github(request))
    monkeypatch.setattr(runner, "SavedBuildClient", partial(SavedBuildClient, transport=transport))
    monkeypatch.setattr("build_fixer.mcp_server.server.refuse_huge_archive", lambda archive: None)
    monkeypatch.setattr("build_fixer.mcp_server.server.replace_file", lambda archive, *rest: b"new")

    async def run_tests(self: Sandbox, archive: bytes) -> SandboxRun:
        answer = setup.runs.pop(0)
        if isinstance(answer, SandboxError):
            raise answer
        return answer

    monkeypatch.setattr(Sandbox, "run_tests", run_tests)
    return setup


def groq_with(*answers: dict[str, object] | httpx.Response) -> FakeGroq:
    # The model must see the file once, or the agent refuses the name of the file.
    seen = look_up(("read_file", {"path": TO_FIX.file}))
    return FakeGroq(seen, say("ready"), *answers)


def failed() -> SandboxRun:
    return SandboxRun("tests", "failed", 1, 1.0, f"{LINE}\n1 failed in 0.1s\n".encode(), False)


def passed() -> SandboxRun:
    return SandboxRun("tests", "passed", 0, 1.0, b"1 passed in 0.1s\n", False)


async def test_a_proven_fix_is_saved_with_everything_we_need(setup: Setup) -> None:
    setup.runs = [failed(), passed()]
    groq = groq_with(say(EXPLANATION), say(FIX))

    result = await setup.run(groq)

    assert result.is_proven
    assert result.cause == "percent_of rounds down."
    assert result.log_lines == [LINE]
    assert "+    return (amount_paise * percent + 50) // 100" in result.diff
    assert (result.tests_before, result.tests_after) == ("1 failed", "1 passed")
    assert result.model_calls == 4
    # The model saw the saved log of this build, and never our right answer.
    assert LINE in str(groq.questions[0])
    assert TO_FIX.cause not in str(groq.questions)


async def test_not_sure_is_a_result(setup: Setup) -> None:
    result = await setup.run(groq_with(say(EXPLANATION | {"is_sure": False})))

    assert not result.is_sure
    assert not result.has_fix


async def test_a_limit_of_the_agent_is_a_result(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = CONFIG.limits.model_copy(update={"max_model_calls": 1})
    monkeypatch.setattr(f"{__name__}.CONFIG", CONFIG.model_copy(update={"limits": limits}))

    result = await setup.run(groq_with(say(EXPLANATION)))

    assert result.problems == ["Stopped: all 1 model calls are used."]
    assert result.model_calls is None


async def test_a_problem_outside_the_agent_is_never_a_result(setup: Setup) -> None:
    busy = httpx.Response(429, json={"error": {"message": "limit"}})

    with pytest.raises(EvaluationError, match="Groq's limit"):
        await setup.run(groq_with(busy))
    # Here the agent itself would go on and only say that it has no fix.
    setup.runs = [failed()]
    with pytest.raises(EvaluationError, match="Groq's limit"):
        await setup.run(groq_with(say(EXPLANATION), busy))
    setup.runs = [SandboxError("Docker is not running.")]
    with pytest.raises(EvaluationError, match="Docker is not running"):
        await setup.run(groq_with(say(EXPLANATION), say(FIX)))
    setup.github = lambda request: httpx2.Response(500)
    with pytest.raises(EvaluationError, match="GitHub has a problem"):
        await setup.run(groq_with(say(EXPLANATION)))


def refused(code: str) -> httpx.Response:
    error = {"code": code, "message": "private details"}
    return httpx.Response(400, json={"error": error})


async def test_an_unreadable_answer_gets_one_more_try_and_is_counted(setup: Setup) -> None:
    setup.runs = [failed(), passed()]
    seen = look_up(("read_file", {"path": TO_FIX.file}))
    groq = FakeGroq(refused("output_parse_failed"), seen, say("ready"), say(EXPLANATION), say(FIX))

    result = await setup.run(groq)

    assert result.is_proven
    assert result.stopped_tries == 1


async def test_two_unreadable_answers_are_a_result(setup: Setup) -> None:
    groq = FakeGroq(refused("output_parse_failed"), refused("output_parse_failed"))

    result = await setup.run(groq)

    assert not result.is_sure
    assert result.stopped_tries == 2
    assert len(groq.questions) == 2


async def test_the_cause_is_kept_when_only_the_fix_is_unreadable(setup: Setup) -> None:
    setup.runs = [failed(), failed()]
    seen = look_up(("read_file", {"path": TO_FIX.file}))
    one_try: list[dict[str, Any] | httpx.Response] = [
        seen,
        say("ready"),
        say(EXPLANATION),
        refused("output_parse_failed"),
    ]

    result = await setup.run(FakeGroq(*one_try, *one_try))

    assert result.is_sure
    assert not result.has_fix
    assert result.stopped_tries == 2


async def test_another_refusal_stops_the_round_and_names_the_reason(setup: Setup) -> None:
    with pytest.raises(EvaluationError, match="Groq's reason: blocked_api_access") as caught:
        await setup.run(FakeGroq(refused("blocked_api_access")))

    assert "private details" not in str(caught.value)


class Rounds:
    """Counts the builds that really run."""

    def __init__(self) -> None:
        self.ran: list[int] = []
        self.stop_at: int | None = None

    async def run_build(self, build: BrokenBuild) -> BuildResult:
        if build.id == self.stop_at:
            raise EvaluationError("Groq's limit is reached.")
        self.ran.append(build.id)
        return result(build.id)


async def test_a_stopped_round_continues_where_it_stopped(tmp_path: Path) -> None:
    file = ResultFile(tmp_path, "round-1")
    builds = [BUILDS[number] for number in (1, 2, 3)]
    rounds = Rounds()

    rounds.stop_at = 2
    with pytest.raises(EvaluationError):
        await run_round(builds, file, rounds.run_build, version="v1", pause_seconds=0)
    rounds.stop_at = None
    await run_round(builds, file, rounds.run_build, version="v1", pause_seconds=0)

    assert rounds.ran == [1, 2, 3]
    assert [each.build_id for each in file.load()] == [1, 2, 3]


async def test_one_round_measures_only_one_agent(tmp_path: Path) -> None:
    file = ResultFile(tmp_path, "round-1")
    file.add(result(1))

    with pytest.raises(EvaluationError, match="has changed"):
        await run_round([BUILDS[2]], file, Rounds().run_build, version="v2", pause_seconds=0)
