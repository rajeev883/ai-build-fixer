"""Tests of the model connection. Only the internet is replaced by a fake."""

import json
import sys
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest
from langchain_groq import ChatGroq
from pydantic import SecretStr

from build_fixer.agent import budget as budget_module
from build_fixer.agent.budget import Budget
from build_fixer.agent.config import Limits, ModelConfig, Price
from build_fixer.agent.errors import ConfigError, LimitReachedError, ModelError
from build_fixer.agent.limits import Usage
from build_fixer.agent.model import create_model

CONFIG = ModelConfig(
    provider="groq", name="test-model", max_output_tokens=50, timeout_seconds=7, max_retries=1
)
LIMITS = Limits(max_model_calls=10, max_cost_usd=Decimal("0.03"))
PRICE = Price(input_per_million_usd=Decimal("0.33"), output_per_million_usd=Decimal("0.71"))
TOKENS = {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def limit_checks(monkeypatch: pytest.MonkeyPatch) -> list[Usage]:
    """Replaces check_limits, which has its own tests, and notes every time it is asked."""
    checks: list[Usage] = []
    monkeypatch.setattr(budget_module, "check_limits", lambda usage, limits: checks.append(usage))
    return checks


def fake_groq(handler: Handler) -> ChatGroq:
    return ChatGroq(
        model="test-model",
        api_key=SecretStr("test-value"),
        max_retries=0,
        http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


def answer(usage: dict[str, int] | None) -> httpx.Response:
    body: dict[str, Any] = {
        "id": "1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "ready"},
            }
        ],
    }
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


@pytest.mark.anyio
async def test_counts_the_calls_and_the_cost(limit_checks: list[Usage]) -> None:
    requests: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return answer(TOKENS)

    budget = Budget(LIMITS, PRICE)
    first = await budget.ask(fake_groq(handler), "Are you ready?")
    await budget.ask(fake_groq(handler), "And now?")

    assert first.text == "ready"
    assert requests[0]["messages"] == [{"role": "user", "content": "Are you ready?"}]
    # One call: 1000 * 0.33 / 1,000,000 + 100 * 0.71 / 1,000,000 = 0.000401
    assert limit_checks == [Usage(), Usage(1, Decimal("0.000401"))]
    assert budget.usage == Usage(2, Decimal("0.000802"))


@pytest.mark.anyio
async def test_does_not_ask_the_model_after_a_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(usage: Usage, limits: Limits) -> None:
        raise LimitReachedError("stop")

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the model was asked")

    monkeypatch.setattr(budget_module, "check_limits", stop)
    budget = Budget(LIMITS, PRICE)

    with pytest.raises(LimitReachedError):
        await budget.ask(fake_groq(handler), "Hello")
    assert budget.usage == Usage()


@pytest.mark.anyio
async def test_stops_when_the_token_numbers_are_missing(limit_checks: list[Usage]) -> None:
    with pytest.raises(ModelError, match="how many tokens"):
        await Budget(LIMITS, PRICE).ask(fake_groq(lambda _: answer(None)), "Hello")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "GROQ_API_KEY"), (429, "limit for your account"), (400, "HTTP 400")],
)
async def test_explains_a_refusal_and_counts_the_call(
    limit_checks: list[Usage], status: int, message: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "private details"}})

    budget = Budget(LIMITS, PRICE)
    with pytest.raises(ModelError, match=message) as caught:
        await budget.ask(fake_groq(handler), "Hello")

    assert "private details" not in str(caught.value)
    assert budget.usage == Usage(model_calls=1)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("problem", "message"),
    [(httpx.ReadTimeout("x"), "in time"), (httpx.ConnectError("x"), "could not be reached")],
)
async def test_explains_a_connection_problem(
    limit_checks: list[Usage], problem: Exception, message: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise problem

    with pytest.raises(ModelError, match=message):
        await Budget(LIMITS, PRICE).ask(fake_groq(handler), "Hello")


def test_groq_model_uses_the_config_and_hides_the_key() -> None:
    model = create_model(CONFIG, {"GROQ_API_KEY": " test-value "})

    assert isinstance(model, ChatGroq)
    assert model.groq_api_key is not None
    assert model.groq_api_key.get_secret_value() == "test-value"
    assert (model.model_name, model.max_tokens) == ("test-model", 50)
    assert (model.request_timeout, model.max_retries) == (7, 1)
    assert "test-value" not in repr(model)


def test_a_missing_key_or_region_is_explained() -> None:
    with pytest.raises(ConfigError, match="GROQ_API_KEY"):
        create_model(CONFIG, {"GROQ_API_KEY": ""})
    with pytest.raises(ConfigError, match="AWS_REGION"):
        create_model(CONFIG.model_copy(update={"provider": "bedrock"}), {})


def test_bedrock_without_its_package_says_what_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "langchain_aws", None)

    with pytest.raises(ConfigError, match="--extra bedrock"):
        create_model(CONFIG.model_copy(update={"provider": "bedrock"}), {"AWS_REGION": "x"})


def test_bedrock_model_uses_the_config() -> None:
    """Runs only where the extra package is installed. It does not contact AWS."""
    aws = pytest.importorskip("langchain_aws")
    config = CONFIG.model_copy(update={"provider": "bedrock", "name": "amazon.nova-lite-v1:0"})

    model = create_model(config, {"AWS_REGION": "us-east-1"})

    assert isinstance(model, aws.ChatBedrockConverse)
    assert model.max_tokens == 50
