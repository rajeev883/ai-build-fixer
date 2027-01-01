from typing import Any

import pytest

from build_fixer.agent.proof import (
    count_tests,
    describe_run,
    find_test_problem,
    is_same_line,
    why_not_testable,
)

LINE = "E       assert 0 == 10000"
FAILED = f"{LINE}\n========= 2 failed, 16 passed in 0.90s ========="


def result(outcome: str, output: str, *, step: str = "tests") -> dict[str, Any]:
    return {"step": step, "outcome": outcome, "output": output, "failed_checks": []}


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
    ("line", "output"),
    [
        (
            "E   ImportError: cannot import name 'a' (/home/runner/work/shop/src/shop/main.py)",
            "E   ImportError: cannot import name 'a' (/work/code/src/shop/main.py)",
        ),
        (
            "##[error]src/shop/main.py:3:28: F401 `os` imported but unused",
            "::error title=ruff,line=3::src/shop/main.py:3:28: F401 `os` imported but unused",
        ),
    ],
)
def test_the_same_line_can_look_a_little_different(line: str, output: str) -> None:
    assert is_same_line(line, f"before\n{output}\nafter")


@pytest.mark.parametrize(
    ("line", "output"),
    [
        ("Error in /home/runner/shop/main.py", "Error in /work/code/shop/prices.py"),
        ("Error in src/shop/main.py", "Error in src/other/main.py"),
        ("##[error]", "anything at all"),
        ("/home/runner/work/shop/", "anything at all"),
    ],
)
def test_other_lines_are_not_the_same(line: str, output: str) -> None:
    assert not is_same_line(line, output)


def test_the_summary_names_the_other_failed_checks() -> None:
    run = result("failed", "== 18 passed in 0.9s ==") | {"failed_checks": ["Lint", "Types"]}

    assert describe_run(run) == "18 passed. Failed: Lint, Types"
    assert describe_run(run | {"failed_checks": ["Tests"]}) == "18 passed"


@pytest.mark.parametrize(
    ("before", "reason"),
    [
        (result("failed", "no network", step="install"), "could not be installed"),
        (result("timeout", "Downloading mypy", step="install"), "took too long"),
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
