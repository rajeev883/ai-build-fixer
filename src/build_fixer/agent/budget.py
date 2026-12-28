"""The only way the agent asks the model: checks the limits first, then counts what was used."""

from decimal import Decimal
from typing import Any

import groq
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable

from build_fixer.agent.config import Limits, Price
from build_fixer.agent.errors import ModelError
from build_fixer.agent.limits import Usage, check_limits

ONE_MILLION = 1_000_000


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
        self, model: Runnable[LanguageModelInput, Any], prompt: LanguageModelInput
    ) -> AIMessage:
        check_limits(self._usage, self._limits)
        # Count the call before it starts, so a call that fails counts too.
        self._usage = Usage(self._usage.model_calls + 1, self._usage.cost_usd)

        try:
            answer = await model.ainvoke(prompt)
        except groq.GroqError as error:
            raise ModelError(_explain(error)) from error

        if not isinstance(answer, AIMessage) or answer.usage_metadata is None:
            # Without the numbers the cost limit would never be reached.
            raise ModelError("The model did not say how many tokens it used, so we stop here.")
        self._usage = Usage(
            self._usage.model_calls,
            self._usage.cost_usd
            + self._cost(
                answer.usage_metadata["input_tokens"], answer.usage_metadata["output_tokens"]
            ),
        )
        return answer

    def _cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return (
            input_tokens * self._price.input_per_million_usd
            + output_tokens * self._price.output_per_million_usd
        ) / ONE_MILLION


def _explain(error: groq.GroqError) -> str:
    # The provider's own text is left out: it can repeat parts of the request.
    match error:
        case groq.AuthenticationError():
            return "Groq refused the key. Check GROQ_API_KEY in .env."
        case groq.RateLimitError():
            return "Groq's limit for your account is reached. Wait a while, then try again."
        case groq.APITimeoutError():
            return "Groq did not answer in time."
        case groq.APIConnectionError():
            return "Groq could not be reached. Check the internet connection."
        case groq.APIStatusError():
            return f"Groq refused the request (HTTP {error.status_code})."
        case _:
            return "Groq sent an answer we cannot use."
