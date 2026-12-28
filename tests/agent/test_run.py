"""When the agent asks for a pull request, and what it sends."""

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from build_fixer.agent.errors import ToolFailedError
from build_fixer.agent.explanation import Explanation, Kind
from build_fixer.agent.fix import Fix
from build_fixer.agent.graph import LOOKUP_TOOLS, Report
from build_fixer.agent.limits import Usage
from build_fixer.agent.report import write_report
from build_fixer.agent.run import open_pull_request
from build_fixer.agent.tools import BuildTools

pytestmark = pytest.mark.anyio

URL = "https://github.com/octo/shop/pull/4"
REPORT = Report(
    run_id=7,
    title="Update pricing",
    url="https://example.com/7",
    explanation=Explanation(
        is_sure=True,
        kind=Kind.FAILED_TEST,
        cause="It starts too late.",
        file="src/pricing.py",
        log_lines=["assert 0 == 1"],
    ),
    log_lines=["E   assert 0 == 1"],
    problems=[],
    fix=Fix(can_fix=True, summary="It includes the limit.", edits=[]),
    diff="-a\n+b",
    no_fix_reasons=[],
    tests_before="1 failed",
    tests_after="1 passed",
    not_tested_reason="",
    usage=Usage(4, Decimal("0.001")),
    fixed_text="b\n",
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeTools(BuildTools):
    def __init__(self, error: ToolFailedError | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._error = error

    async def call(self, name: str, **arguments: Any) -> dict[str, Any]:
        self.calls.append((name, arguments))
        if self._error is not None:
            raise self._error
        return {"url": URL}


async def test_opens_a_pull_request_for_a_tested_fix() -> None:
    tools = FakeTools()

    report = await open_pull_request(REPORT, tools)

    assert tools.calls == [
        (
            "open_fix_pull_request",
            {
                "run_id": 7,
                "changed_file": {"path": "src/pricing.py", "text": "b\n"},
                "cause": "It starts too late.",
                "summary": "It includes the limit.",
                "log_lines": ["E   assert 0 == 1"],
                "tests_before": "1 failed",
                "tests_after": "1 passed",
            },
        )
    ]
    assert f"Pull request: {URL}" in write_report(report)


@pytest.mark.parametrize(
    ("report", "reason"),
    [
        (replace(REPORT, not_tested_reason="Docker is not running."), "The fix is not tested."),
        (replace(REPORT, fix=None), "There is no fix."),
        (replace(REPORT, explanation=None, fix=None), "There is no fix."),
    ],
)
async def test_opens_none_without_a_tested_fix(report: Report, reason: str) -> None:
    tools = FakeTools()

    result = await open_pull_request(report, tools)

    assert tools.calls == []
    assert f"No pull request. {reason}" in write_report(result)


async def test_a_refused_pull_request_does_not_lose_the_report() -> None:
    result = await open_pull_request(REPORT, FakeTools(ToolFailedError("The branch is newer.")))

    text = write_report(result)
    assert "No pull request. The branch is newer." in text
    assert "It starts too late." in text


def test_the_model_never_sees_the_tool() -> None:
    assert "open_fix_pull_request" not in LOOKUP_TOOLS
