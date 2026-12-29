"""Tests of the report and of the command that prints it."""

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from build_fixer.agent.connection import first_error, open_tools
from build_fixer.agent.errors import ToolFailedError
from build_fixer.agent.explanation import Explanation, Kind
from build_fixer.agent.fix import Fix
from build_fixer.agent.graph import Report
from build_fixer.agent.limits import Usage
from build_fixer.agent.report import printable, write_report

PROJECT_ROOT = Path(__file__).parents[2]


def report(
    explanation: Explanation | None,
    *lines: str,
    problems: list[str],
    fix: Fix | None = None,
    no_fix_reasons: tuple[str, ...] = (),
    not_tested_reason: str = "",
) -> Report:
    return Report(
        run_id=1,
        title="Update pricing",
        url="https://example.com/1",
        explanation=explanation,
        log_lines=list(lines),
        problems=problems,
        fix=fix,
        diff="-    if a > b:\n+    if a >= b:" if fix else "",
        no_fix_reasons=list(no_fix_reasons),
        tests_before="2 failed, 16 passed",
        tests_after="" if not_tested_reason else "18 passed",
        not_tested_reason=not_tested_reason,
        usage=Usage(3, Decimal("0.0012034")),
    )


def explanation(*, is_sure: bool) -> Explanation:
    return Explanation(
        is_sure=is_sure,
        kind=Kind.FAILED_TEST,
        cause="It starts\x1b[2J too late.",
        file="src/pricing.py",
        log_lines=[],
    )


def test_shows_the_cause_and_the_proof() -> None:
    text = write_report(report(explanation(is_sure=True), "E   assert 0 == 10000", problems=[]))

    assert "Result: CAUSE FOUND" in text
    assert "Kind:   failed test" in text
    assert "File:   src/pricing.py" in text
    assert "  | E   assert 0 == 10000" in text
    assert "A person must check this." in text
    assert "3 model calls, $0.0012" in text
    # This code would clear the terminal.
    assert "\x1b" not in text


def test_special_spaces_become_normal_spaces() -> None:
    assert printable("100,000\u202fpaise\nor\u00a0more\x1b") == "100,000 paise\nor more"


FIX = Fix(can_fix=True, summary="It includes the limit.", edits=[])


def test_shows_the_fix_and_the_tests() -> None:
    text = write_report(report(explanation(is_sure=True), problems=[], fix=FIX))

    assert "Suggested fix:\nIt includes the limit." in text
    assert "  -    if a > b:\n  +    if a >= b:" in text
    assert "without the fix: 2 failed, 16 passed\n  with the fix:    18 passed" in text
    assert "NOT TESTED" not in text


def test_says_clearly_that_a_fix_is_not_tested() -> None:
    text = write_report(
        report(
            explanation(is_sure=True),
            problems=[],
            fix=FIX,
            not_tested_reason="Docker is not running.",
        )
    )

    assert "This fix is NOT TESTED. Docker is not running." in text
    assert "with the fix:" not in text


def test_says_why_there_is_no_fix() -> None:
    text = write_report(
        report(explanation(is_sure=True), problems=[], no_fix_reasons=("It is a test.\nReally.",))
    )

    assert "No fix:\n  - It is a test.\n    Really." in text


def test_says_clearly_when_there_is_no_answer() -> None:
    assert "Result: NOT SURE" in write_report(report(explanation(is_sure=False), problems=[]))
    text = write_report(report(None, problems=["This line is not in the log"]))
    assert "Result: NO CAUSE" in text
    assert "  - This line is not in the log" in text


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_starts_the_real_server_and_unpacks_its_error(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    settings = {
        "ALLOWED_REPOSITORIES": "octo/shop",
        "AUDIT_LOG_PATH": str(tmp_path / "audit.jsonl"),
        "GROQ_API_KEY": "test-value",
    }

    with pytest.raises(Exception) as caught:  # noqa: B017, PT011
        async with open_tools(settings, "someone/else") as tools:
            await tools.call("list_failed_runs")

    error = first_error(caught.value)
    assert isinstance(error, ToolFailedError)
    assert "not in the allowed list" in str(error)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"ALLOWED_REPOSITORIES": ""}, "ALLOWED_REPOSITORIES is empty"),
        ({"GROQ_API_KEY": ""}, "GROQ_API_KEY is empty"),
    ],
)
def test_the_command_explains_a_missing_setting(changes: dict[str, str], message: str) -> None:
    settings = {"ALLOWED_REPOSITORIES": "octo/shop", "GROQ_API_KEY": "test-value"}

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "build_fixer.agent"],
        env=dict(os.environ) | settings | changes,
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 1
    assert f"Problem: {message}" in result.stderr
    assert "Traceback" not in result.stderr
