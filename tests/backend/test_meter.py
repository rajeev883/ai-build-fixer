"""The meter must agree with the agent's own count, and also work when the agent stops."""

from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fakes import CONFIG, FakeGroq, broken_build, run_agent, say
from harness import Harness
from test_graph import FIX, GOOD

from build_fixer.agent.errors import LimitReachedError, ModelError
from build_fixer.agent.graph import Report
from build_fixer.backend.meter import Meter, Outcome, outcome_of

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def github(tmp_path: Path) -> Harness:
    harness = Harness(tmp_path / "audit.jsonl")
    harness.answer = broken_build()
    return harness


async def test_counts_the_same_as_the_agent(github: Harness) -> None:
    groq = FakeGroq(say("ready"), say(GOOD))
    meter = Meter(CONFIG)

    report = await run_agent(github, meter.listen_to(groq.model))

    spent = meter.spent(Outcome.TESTED_FIX)
    assert report.usage.model_calls == len(groq.questions) == spent.model_calls > 0
    assert spent.cost_usd == report.usage.cost_usd > 0
    assert spent.model == CONFIG.model.name


async def test_knows_the_cost_when_the_agent_reaches_its_limit(github: Harness) -> None:
    limits = CONFIG.limits.model_copy(update={"max_model_calls": 1})
    config = CONFIG.model_copy(update={"limits": limits})
    meter = Meter(config)

    with pytest.raises(LimitReachedError):
        await run_agent(github, meter.listen_to(FakeGroq(say("ready")).model), config=config)

    spent = meter.spent(Outcome.LIMIT)
    assert (spent.model_calls, spent.input_tokens, spent.output_tokens) == (1, 1000, 100)


async def test_a_call_that_fails_counts_as_a_call(github: Harness) -> None:
    meter = Meter(CONFIG)
    groq = FakeGroq(say("ready"), httpx.Response(500, json={}))

    with pytest.raises(ModelError):
        await run_agent(github, meter.listen_to(groq.model))

    spent = meter.spent(Outcome.ERROR)
    assert (spent.model_calls, spent.input_tokens) == (2, 1000)


async def test_two_meters_do_not_mix() -> None:
    model = FakeGroq(say("one"), say("two"), say("three")).model
    first, second = Meter(CONFIG), Meter(CONFIG)

    await first.listen_to(model).ainvoke("a question")
    await second.listen_to(model).ainvoke("a question")
    await model.ainvoke("a question that nobody counts")

    assert first.spent(Outcome.ERROR).model_calls == 1
    assert second.spent(Outcome.ERROR).model_calls == 1


def test_measures_the_time() -> None:
    times = iter([100.0, 112.34])

    assert Meter(CONFIG, clock=lambda: next(times)).spent(Outcome.ERROR).seconds == 12.3


async def test_names_how_the_job_ended(github: Harness) -> None:
    answers = say("ready"), say(GOOD | {"file": "src/sample_shop/pricing.py"}), say(FIX)
    report: Report = await run_agent(github, FakeGroq(*answers).model)
    assert report.fix is not None and report.explanation is not None
    tested = replace(report, not_tested_reason="")
    cause = replace(tested, fix=None)
    unsure = report.explanation.model_copy(update={"is_sure": False})

    assert outcome_of(replace(tested, pull_request_url="https://x")) == Outcome.PULL_REQUEST
    assert outcome_of(tested) == Outcome.TESTED_FIX
    assert outcome_of(replace(tested, not_tested_reason="No Docker.")) == Outcome.UNTESTED_FIX
    assert outcome_of(cause) == Outcome.CAUSE_ONLY
    assert outcome_of(replace(cause, explanation=unsure)) == Outcome.NO_CAUSE
    assert outcome_of(replace(cause, explanation=None)) == Outcome.NO_CAUSE
