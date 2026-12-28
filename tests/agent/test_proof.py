from typing import Any

import pytest

from build_fixer.agent.proof import count_tests, find_test_problem, why_not_testable

LINE = "E       assert 0 == 10000"
FAILED = f"{LINE}\n========= 2 failed, 16 passed in 0.90s ========="


def result(outcome: str, output: str, *, step: str = "tests") -> dict[str, Any]:
    return {"step": step, "outcome": outcome, "output": output}


@pytest.mark.parametrize(
    ("output", "summary", "ran"),
    [
        (FAILED, "2 failed, 16 passed", 18),
        ("== 1 failed, 3 passed, 2 skipped, 1 warning in 61.20s (0:01:01) ==", None, 4),
        ("4 passed in 0.10s", "4 passed", 4),
        ("== 1 error in 0.10s ==", "1 error", 1),
        # A program can print such a line too. The last one counts.
        ("99 passed in 1s\n== 1 passed in 0.10s ==", "1 passed", 1),
    ],
)
def test_counts_the_tests_that_ran(output: str, summary: str | None, ran: int) -> None:
    count = count_tests(output)

    assert count is not None
    assert count.ran == ran
    assert summary in (None, count.summary)


def test_the_same_failure_can_prove_a_fix() -> None:
    assert why_not_testable(result("failed", FAILED), ["something else", LINE]) is None


@pytest.mark.parametrize(
    ("before", "reason"),
    [
        (result("failed", "no network", step="install"), "could not be installed"),
        (result("passed", "== 18 passed in 0.9s =="), "pass in the sandbox even without"),
        (result("timeout", LINE), "did not finish"),
        (result("failed", "E   OSError\n== 1 failed in 0.9s =="), "in another way"),
    ],
)
def test_other_results_prove_nothing(before: dict[str, Any], reason: str) -> None:
    assert reason in str(why_not_testable(before, [LINE]))


def test_accepts_a_fix_only_when_all_tests_ran_and_passed() -> None:
    assert find_test_problem(result("passed", "== 18 passed in 0.9s =="), ran_before=18) is None


@pytest.mark.parametrize(
    ("after", "problem"),
    [
        (result("failed", FAILED), "2 failed, 16 passed"),
        (result("out_of_memory", ""), "out of memory"),
        # The program ended early, but without an error.
        (result("passed", ""), "Only 0 tests ran"),
        (result("passed", "== 16 passed, 2 skipped in 0.9s =="), "Only 16 tests ran"),
    ],
)
def test_refuses_a_fix_that_is_not_proven(after: dict[str, Any], problem: str) -> None:
    assert problem in str(find_test_problem(after, ran_before=18))


def test_a_long_output_is_cut_for_the_model() -> None:
    problem = find_test_problem(result("failed", "x\n" * 5000 + FAILED), ran_before=18)

    assert problem is not None
    assert len(problem) < 2200
    assert problem.endswith("=========")
