"""Decides from two runs in the sandbox if a fix works. A model must not judge its own fix."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from build_fixer.agent.explanation import MIN_QUOTE_CHARACTERS
from build_fixer.agent.reading import shorten_start
from build_fixer.sandbox.sandbox import TESTS

MAX_OUTPUT_CHARACTERS = 2000

# The last line of pytest, such as "===== 2 failed, 16 passed in 0.90s ====="
_SUMMARY = re.compile(r"^(?:=+ )?(\d+ [a-z]+(?:, \d+ [a-z]+)*) in \d", re.MULTILINE)
# Skipped tests are left out on purpose: a test that is skipped now does not count as run.
_RAN = re.compile(r"(\d+) (?:passed|failed|errors?)\b")

# The folders in front of a file name, such as "/home/runner/work/". Not in "src/shop.py".
_FOLDERS = re.compile(r"(?<![\w.])/(?:[\w.@+~-]+/)+")


@dataclass(frozen=True)
class TestCount:
    __test__ = False  # pytest must not take this class for a test

    summary: str
    ran: int


def count_tests(output: str) -> TestCount | None:
    summaries = _SUMMARY.findall(output)
    if not summaries:
        return None
    return TestCount(summaries[-1], sum(int(number) for number in _RAN.findall(summaries[-1])))


def describe_run(result: dict[str, Any]) -> str:
    """One line for a person, such as "61 passed. Failed: Lint"."""
    count = count_tests(result["output"])
    summary = count.summary if count else ""
    others = [name for name in result["failed_checks"] if name != TESTS]
    return f"{summary}. Failed: {', '.join(others)}" if others else summary


def is_same_line(line: str, output: str) -> bool:
    """True if the output has the line of the build log.

    The code is in another folder in the sandbox, and only GitHub writes ##[error].
    """
    wanted = _comparable(line)
    return len(wanted) >= MIN_QUOTE_CHARACTERS and any(
        wanted in _comparable(other) for other in output.split("\n")
    )


def _comparable(line: str) -> str:
    return " ".join(_FOLDERS.sub("", line.replace("##[error]", "")).split())


def why_not_testable(result: dict[str, Any], log_lines: Sequence[str]) -> str | None:
    """Look at the run without the fix. It must fail like the build did, or it proves nothing."""
    if result["step"] != "tests":
        if result["outcome"] == "timeout":
            return (
                "Downloading the packages took too long in the sandbox. "
                "The internet connection may be slow."
            )
        return "The packages could not be installed in the sandbox."
    if result["outcome"] == "passed":
        return "The tests pass in the sandbox even without the fix."
    if count_tests(result["output"]) is None:
        return "The tests did not finish in the sandbox, even without the fix."
    if not any(is_same_line(line, result["output"]) for line in log_lines):
        return "The tests fail in the sandbox in another way than in the build."
    return None


def find_test_problem(result: dict[str, Any], *, ran_before: int) -> str | None:
    """Look at the run with the fix. None means that it works."""
    if result["outcome"] != "passed":
        return (
            f"The tests do not pass with this fix ({result['outcome'].replace('_', ' ')}). "
            "The end of the output:\n" + shorten_start(result["output"], MAX_OUTPUT_CHARACTERS)
        )
    count = count_tests(result["output"])
    # Code that ends the program early can look like a success.
    if count is None or count.ran < ran_before:
        ran = 0 if count is None else count.ran
        return f"Only {ran} tests ran with this fix, but {ran_before} ran before."
    return None
