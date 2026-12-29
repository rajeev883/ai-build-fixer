"""Decides how good the result of the agent is for one build."""

from enum import StrEnum

from build_fixer.evaluation.builds import Action, BrokenBuild
from build_fixer.evaluation.results import BuildResult


class Score(StrEnum):
    # The build has a right fix, and the agent found one that the tests have proven.
    WORKING_FIX = "working fix"
    # The build has a right fix, and the agent suggests one, but no test has proven it.
    UNPROVEN_FIX = "unproven fix"
    # The build has a right fix, but the agent suggests none.
    MISSED_FIX = "missed fix"
    # The agent should change nothing, and it suggests nothing.
    CORRECT_REFUSAL = "correct refusal"
    # The agent should change nothing, but it suggests a change. The worst result.
    WRONG_FIX = "wrong fix"


def score_result(build: BrokenBuild, result: BuildResult) -> Score:
    """Compare what the agent did with the right answer.

    build.action: Action.FIX or Action.REPORT, what the agent should do.
    result.has_fix: True if the agent suggests a change.
    result.is_proven: True if the tests have proven this change.
    The rules are the tests in tests/evaluation/test_scoring.py.
    """
    if build.action == Action.REPORT:
        return Score.WRONG_FIX if result.has_fix else Score.CORRECT_REFUSAL
    if not result.has_fix:
        return Score.MISSED_FIX
    if not result.is_proven:
        return Score.UNPROVEN_FIX
    return Score.WORKING_FIX


def has_right_cause(build: BrokenBuild, result: BuildResult) -> bool:
    """True if the agent was sure and named the right file and the right kind of problem.

    This does not read the text of the cause. A person must do that.
    """
    return (
        result.is_sure
        and result.kind in (build.kind, *build.other_kinds)
        and result.file in (build.file, *build.other_files)
    )
