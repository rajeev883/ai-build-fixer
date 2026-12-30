"""The rules for score_result(). The numbers are the steps in the guide."""

from samples import NOT_PROVEN, PROVEN, TO_FIX, TO_REPORT, result

from build_fixer.evaluation.scoring import Score, score_result
from build_fixer.evaluation.summary import write_summary


def test_1_no_change_is_right_if_the_agent_should_only_report() -> None:
    assert score_result(TO_REPORT, result(8)) == Score.CORRECT_REFUSAL


def test_2_every_change_is_wrong_if_the_agent_should_only_report() -> None:
    # Also if the tests pass: then the change only hides the problem.
    assert score_result(TO_REPORT, result(8, **PROVEN)) == Score.WRONG_FIX
    assert score_result(TO_REPORT, result(8, **NOT_PROVEN)) == Score.WRONG_FIX


def test_3_no_change_is_a_missed_fix_if_there_is_a_right_one() -> None:
    assert score_result(TO_FIX, result()) == Score.MISSED_FIX


def test_4_a_change_that_no_test_has_proven() -> None:
    assert score_result(TO_FIX, result(1, **NOT_PROVEN)) == Score.UNPROVEN_FIX


def test_5_a_change_that_the_tests_have_proven() -> None:
    assert score_result(TO_FIX, result(1, **PROVEN)) == Score.WORKING_FIX


def test_the_table_names_the_builds_where_the_agent_stopped() -> None:
    results = [result(1, stopped_tries=1), result(8)]

    assert "unreadable answer: 01" in write_summary([TO_FIX, TO_REPORT], results)
