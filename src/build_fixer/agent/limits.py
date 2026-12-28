"""Decides whether the agent may ask the model again for this build."""

from dataclasses import dataclass
from decimal import Decimal

from build_fixer.agent.config import Limits
from build_fixer.agent.errors import LimitReachedError


@dataclass(frozen=True)
class Usage:
    """What the agent has used for one build so far."""

    model_calls: int = 0
    cost_usd: Decimal = Decimal(0)


def check_limits(usage: Usage, limits: Limits) -> None:
    """Raise LimitReachedError if a limit is reached. Otherwise do nothing.

    This runs before every model call. The rules are the tests in tests/agent/test_limits.py.
    """
    if usage.model_calls >= limits.max_model_calls:
        raise LimitReachedError(f"Stopped: all {limits.max_model_calls} model calls are used.")
    if usage.cost_usd >= limits.max_cost_usd:
        raise LimitReachedError(f"Stopped: the cost limit of ${limits.max_cost_usd} is reached.")
