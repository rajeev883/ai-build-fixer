"""Counts what one try of a job uses: model calls, tokens, money and time.

The agent has its own count, which stops it at its limits. But if the agent stops with an error,
that count is lost, although the money is spent. So the worker listens to the model itself.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from build_fixer.agent.config import AgentConfig
from build_fixer.agent.graph import Report

ONE_MILLION = 1_000_000


class Outcome(StrEnum):
    """How a try ended. The database saves these words, so do not rename them."""

    PULL_REQUEST = "pull request"
    TESTED_FIX = "tested fix"
    UNTESTED_FIX = "untested fix"
    CAUSE_ONLY = "cause only"
    NO_CAUSE = "no cause"
    LIMIT = "limit"
    ERROR = "error"
    STOPPED = "stopped"


@dataclass(frozen=True)
class Spent:
    """What one try has used, and how it ended."""

    outcome: Outcome
    model: str
    model_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    seconds: float


class Meter(BaseCallbackHandler):
    """Make a new one for each try."""

    # Count at once and in order, and not in another thread.
    run_inline = True

    def __init__(self, config: AgentConfig, clock: Callable[[], float] = time.monotonic) -> None:
        self._model = config.model.name
        self._price = config.price
        self._clock = clock
        self._start = clock()
        self._model_calls = 0
        self._input_tokens = 0
        self._output_tokens = 0

    def listen_to(self, model: BaseChatModel) -> BaseChatModel:
        """The same model, but this meter counts its calls."""
        return model.model_copy(update={"callbacks": [self]})

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[list[BaseMessage]], **kwargs: Any
    ) -> None:
        # Counted at the start, so a call that fails counts too.
        self._model_calls += 1

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generation in (one for group in response.generations for one in group):
            if not isinstance(generation, ChatGeneration):
                continue
            message = generation.message
            if isinstance(message, AIMessage) and message.usage_metadata is not None:
                self._input_tokens += message.usage_metadata["input_tokens"]
                self._output_tokens += message.usage_metadata["output_tokens"]

    def spent(self, outcome: Outcome) -> Spent:
        cost = (
            self._input_tokens * self._price.input_per_million_usd
            + self._output_tokens * self._price.output_per_million_usd
        ) / ONE_MILLION
        return Spent(
            outcome=outcome,
            model=self._model,
            model_calls=self._model_calls,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            cost_usd=cost,
            seconds=round(self._clock() - self._start, 1),
        )


def outcome_of(report: Report) -> Outcome:
    if report.pull_request_url:
        return Outcome.PULL_REQUEST
    if report.fix is not None:
        return Outcome.UNTESTED_FIX if report.not_tested_reason else Outcome.TESTED_FIX
    if report.explanation is not None and report.explanation.is_sure:
        return Outcome.CAUSE_ONLY
    return Outcome.NO_CAUSE
