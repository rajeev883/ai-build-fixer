"""Shared by the evaluation tests: builds from the real list, and results that we make up."""

from decimal import Decimal
from typing import Any

from build_fixer.evaluation.builds import load_builds
from build_fixer.evaluation.results import BuildResult

BUILDS = {build.id: build for build in load_builds()}
# The agent should fix build 1, and only report build 8.
TO_FIX = BUILDS[1]
TO_REPORT = BUILDS[8]

RIGHT_DIFF = (TO_FIX.folder / "fix.patch").read_text(encoding="utf-8")


def result(build_id: int = 1, **changes: Any) -> BuildResult:
    """A result with the right cause and without a fix."""
    build = BUILDS[build_id]
    values: dict[str, Any] = {
        "build_id": build_id,
        "model": "test-model",
        "agent_version": "v1",
        "seconds": 30.0,
        "model_calls": 4,
        "cost_usd": Decimal("0.004"),
        "is_sure": True,
        "kind": build.kind,
        "file": build.file,
        "cause": build.cause,
    }
    return BuildResult(**(values | changes))


PROVEN = {"diff": RIGHT_DIFF, "tests_before": "1 failed", "tests_after": "1 passed"}
NOT_PROVEN = {"diff": RIGHT_DIFF, "not_tested_reason": "The tests pass even without the fix."}
