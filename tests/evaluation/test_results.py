from pathlib import Path

import pytest
from samples import BUILDS, NOT_PROVEN, PROVEN, RIGHT_DIFF, TO_FIX, result

from build_fixer.agent.explanation import Kind
from build_fixer.evaluation import summary
from build_fixer.evaluation.builds import BrokenBuild
from build_fixer.evaluation.errors import EvaluationError
from build_fixer.evaluation.results import BuildResult, ResultFile, agent_version
from build_fixer.evaluation.scoring import Score, has_right_cause
from build_fixer.evaluation.summary import is_same_fix, write_summary

CONFIG = Path(__file__).parents[2] / "config" / "agent.toml"


def test_results_come_back_as_they_were_saved(tmp_path: Path) -> None:
    file = ResultFile(tmp_path / "results", "round-1")
    assert file.load() == []

    file.add(result(1, **PROVEN))
    file.add(result(2, cause="नमस्ते"))

    assert file.load() == [result(1, **PROVEN), result(2, cause="नमस्ते")]


@pytest.mark.parametrize("name", ["", "../round", "Round 1", "a/b", "round-"])
def test_a_round_needs_a_simple_name(tmp_path: Path, name: str) -> None:
    with pytest.raises(EvaluationError):
        ResultFile(tmp_path, name)


def test_a_damaged_file_is_reported(tmp_path: Path) -> None:
    (tmp_path / "round-1.jsonl").write_text('{"build_id": 1}\n', encoding="utf-8")

    with pytest.raises(EvaluationError, match="cannot be read"):
        ResultFile(tmp_path, "round-1").load()


def test_the_version_changes_with_the_settings_of_the_agent(tmp_path: Path) -> None:
    for name in ("agent.toml", "sandbox.toml"):
        (tmp_path / name).write_text(CONFIG.with_name(name).read_text(encoding="utf-8"), "utf-8")
    copy = tmp_path / "agent.toml"

    assert agent_version(copy) == agent_version(CONFIG)
    with (tmp_path / "sandbox.toml").open("a", encoding="utf-8") as file:
        file.write("# changed")
    assert agent_version(copy) != agent_version(CONFIG)


@pytest.mark.parametrize(
    ("changes", "is_right"),
    [
        ({}, True),
        ({"is_sure": False}, False),
        ({"file": "src/sample_shop/main.py"}, False),
        ({"kind": Kind.OTHER}, False),
    ],
)
def test_the_right_cause_needs_the_file_and_the_kind(
    changes: dict[str, object], is_right: bool
) -> None:
    assert has_right_cause(TO_FIX, result(1, **changes)) == is_right


def test_some_builds_have_more_than_one_right_answer() -> None:
    assert has_right_cause(BUILDS[27], result(27, kind=Kind.FAILED_TEST))
    assert has_right_cause(BUILDS[14], result(14, file="pyproject.toml"))


def test_the_same_fix_is_recognized() -> None:
    assert is_same_fix(TO_FIX, result(1, diff=RIGHT_DIFF))
    assert not is_same_fix(TO_FIX, result(1, diff=RIGHT_DIFF.replace("+ 50", "+ 51")))


def test_summary_counts_and_names_the_fixes_to_check(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_score(build: BrokenBuild, result: BuildResult) -> Score:
        return {1: Score.WORKING_FIX, 3: Score.UNPROVEN_FIX, 8: Score.WRONG_FIX}[build.id]

    monkeypatch.setattr(summary, "score_result", fake_score)
    builds = [BUILDS[number] for number in (1, 3, 4, 8)]
    other = {"diff": RIGHT_DIFF.replace("+ 50", "+ 51")}
    results = [
        result(1, **(PROVEN | other)),
        result(3, is_sure=False, **NOT_PROVEN),
        result(8, seconds=1650.0),
    ]

    text = write_summary(builds, results)

    assert "Finished:         3 of 4 builds" in text
    assert "Right cause:      2 of 3" in text
    assert "Working fix:      1 of 2" in text
    assert "Unproven fix:     1 of 2" in text
    assert "Wrong fix:        1 of 1" in text
    assert "Average time:     570 seconds" in text
    assert "Middle time:      30 seconds" in text
    assert "$0.0040" in text
    assert text.endswith("check them: 01")


def test_summary_without_results() -> None:
    assert write_summary([TO_FIX], []) == "There are no results yet."
