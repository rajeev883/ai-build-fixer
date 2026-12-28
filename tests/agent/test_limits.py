"""The rules for check_limits(). The numbers in the names are the steps in the guide."""

from decimal import Decimal

import pytest

from build_fixer.agent.config import Limits
from build_fixer.agent.errors import LimitReachedError
from build_fixer.agent.limits import Usage, check_limits

LIMITS = Limits(max_model_calls=10, max_cost_usd=Decimal("0.03"))


@pytest.mark.parametrize("model_calls", [10, 11])
def test_1_stops_when_all_calls_are_used(model_calls: int) -> None:
    """10 calls are allowed. After the 10th, there must be no 11th."""
    with pytest.raises(LimitReachedError):
        check_limits(Usage(model_calls=model_calls), LIMITS)


@pytest.mark.parametrize("cost", ["0.03", "0.031", "5"])
def test_2_stops_when_the_money_is_used(cost: str) -> None:
    with pytest.raises(LimitReachedError):
        check_limits(Usage(model_calls=1, cost_usd=Decimal(cost)), LIMITS)


@pytest.mark.parametrize(
    "usage",
    [
        Usage(),
        Usage(model_calls=9),
        Usage(model_calls=9, cost_usd=Decimal("0.0299")),
    ],
)
def test_3_does_nothing_below_both_limits(usage: Usage) -> None:
    check_limits(usage, LIMITS)


def test_4_the_messages_name_the_limit() -> None:
    """The person must see which limit stopped the agent, and its size."""
    with pytest.raises(LimitReachedError, match="10 model calls"):
        check_limits(Usage(model_calls=10), LIMITS)
    with pytest.raises(LimitReachedError, match=r"\$0\.03"):
        check_limits(Usage(model_calls=1, cost_usd=Decimal("0.03")), LIMITS)


def test_5_uses_the_limits_it_is_given() -> None:
    """The numbers must come from the config file, not from the function."""
    small = Limits(max_model_calls=2, max_cost_usd=Decimal("0.01"))

    with pytest.raises(LimitReachedError, match="2 model calls"):
        check_limits(Usage(model_calls=2), small)
    with pytest.raises(LimitReachedError, match=r"\$0\.01"):
        check_limits(Usage(model_calls=1, cost_usd=Decimal("0.01")), small)
