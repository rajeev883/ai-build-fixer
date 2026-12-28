"""The only way the agent asks the model: checks the limits first, then counts what was used."""

from decimal import Decimal
from typing import Any

import groq
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel

from build_fixer.agent.config import Limits, Price
from build_fixer.agent.errors import BadAnswerError, ModelError
from build_fixer.agent.limits import Usage, check_limits

ONE_MILLION = 1_000_000

# Groq answers HTTP 400 with one of these codes when the model itself made the mistake.
_BAD_ANSWER_CODES = {"json_validate_failed", "tool_use_failed"}


class Budget:
    """Counts the model calls and the cost of one build. Make a new one for each build."""

    def __init__(self, limits: Limits, price: Price) -> None:
        self._limits = limits
        self._price = price
        self._usage = Usage()

    @property
    def usage(self) -> Usage:
        return self._usage

    async def ask(
        self, model: Runnable[LanguageModelInput, AIMessage], prompt: LanguageModelInput
    ) -> AIMessage:
        answer: object = await self._run(model, prompt)
        self._count(answer)
        assert isinstance(answer, AIMessage)  # noqa: S101 - _count has checked it
        return answer

    async def ask_for[T: BaseModel](
        self, form: type[T], model: BaseChatModel, prompt: LanguageModelInput
    ) -> T:
        """Ask for an answer that fills in a form, and not for free text."""
        # include_raw gives us the token numbers too, also when the form is wrong.
        with_form = model.with_structured_output(
            form, method="json_schema", strict=True, include_raw=True
        )
        answer = await self._run(with_form, prompt)
        self._count(answer["raw"])
        if not isinstance(answer["parsed"], form):
            raise BadAnswerError("The model did not fill in the form correctly.")
        return answer["parsed"]

    async def _run(
        self, model: Runnable[LanguageModelInput, Any], prompt: LanguageModelInput
    ) -> Any:
        check_limits(self._usage, self._limits)
        # Count the call before it starts, so a call that fails counts too.
        self._usage = Usage(self._usage.model_calls + 1, self._usage.cost_usd)
        try:
            return await model.ainvoke(prompt)
        except groq.GroqError as error:
            raise _explain(error) from error

    def _count(self, answer: object) -> None:
        if not isinstance(answer, AIMessage) or answer.usage_metadata is None:
            # Without the numbers the cost limit would never be reached.
            raise ModelError("The model did not say how many tokens it used, so we stop here.")
        tokens = answer.usage_metadata
        self._usage = Usage(
            self._usage.model_calls,
            self._usage.cost_usd + self._cost(tokens["input_tokens"], tokens["output_tokens"]),
        )

    def _cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return (
            input_tokens * self._price.input_per_million_usd
            + output_tokens * self._price.output_per_million_usd
        ) / ONE_MILLION


def _explain(error: groq.GroqError) -> ModelError:
    # The provider's own text is left out: it can repeat parts of the request.
    match error:
        case groq.AuthenticationError():
            return ModelError("Groq refused the key. Check GROQ_API_KEY in .env.")
        case groq.RateLimitError():
            return ModelError(
                "Groq's limit for your account is reached. Wait a while, then try again."
            )
        case groq.APITimeoutError():
            return ModelError("Groq did not answer in time.")
        case groq.APIConnectionError():
            return ModelError("Groq could not be reached. Check the internet connection.")
        case groq.BadRequestError() if _error_code(error) in _BAD_ANSWER_CODES:
            return BadAnswerError("The model wrote an answer that Groq could not read.")
        case groq.APIStatusError():
            return ModelError(f"Groq refused the request (HTTP {error.status_code}).")
        case _:
            return ModelError("Groq sent an answer we cannot use.")


def _error_code(error: groq.APIStatusError) -> object:
    body = error.body
    details = body.get("error") if isinstance(body, dict) else None
    return details.get("code") if isinstance(details, dict) else None
