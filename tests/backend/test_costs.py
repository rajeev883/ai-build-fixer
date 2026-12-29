"""The table that python -m build_fixer.backend.costs prints."""

from datetime import datetime
from decimal import Decimal

from build_fixer.backend.costs import write_costs
from build_fixer.backend.jobs import SavedTry, Total


def test_shows_totals_and_the_last_tries() -> None:
    finished = datetime(2026, 12, 30, 9, 5).astimezone()
    one = SavedTry(7, 1, finished, "pull request", Decimal("0.00379"), 61.4)

    lines = write_costs([("Today", Total(1, 4, 9800, Decimal("0.00379")))], [one]).split("\n")

    assert lines[1].split() == ["Today", "1", "4", "9800", "$0.0038"]
    assert "2026-12-30 09:05    7    1       61    $0.0038  pull request" in lines
    assert "free plan" in lines[-1]


def test_says_when_nothing_is_saved() -> None:
    assert "No costs are saved yet" in write_costs([("Today", Total(0, 0, 0, Decimal(0)))], [])
