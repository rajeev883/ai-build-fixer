from typing import Any

from build_fixer.agent.reading import shorten_end, shorten_start, show_changes, show_logs


def job(log: str, name: str = "Tests") -> dict[str, Any]:
    return {"name": name, "failed_steps": ["Run Tests"], "log": log}


def test_shortens_only_between_lines() -> None:
    assert shorten_end("one\ntwo\nthree", 9) == "one\ntwo\n... (cut)"
    assert shorten_start("one\ntwo\nthree", 9) == "... (cut)\nthree"
    assert shorten_end("one", 3) == shorten_start("one", 3) == "one"


def test_one_very_long_line_is_cut_too() -> None:
    assert shorten_end("x" * 50, 10) == "... (cut)"
    assert shorten_start("x" * 50, 10) == "... (cut)\n" + "x" * 10


def test_shows_only_the_step_that_failed() -> None:
    log = (
        "##[group]Run setup\nDownloading\n##[group]Run pytest\n1 failed\n"
        "##[error]first\n##[error]second\nCleaning up orphan processes"
    )

    assert show_logs({"failed_jobs": [job(log)]}, 1000) == (
        "Job: Tests. Failed step: Run Tests\n"
        "##[group]Run pytest\n1 failed\n##[error]first\n##[error]second"
    )


def test_a_failed_step_without_a_start_mark_is_shown_from_the_top() -> None:
    shown = show_logs({"failed_jobs": [job("one\n##[error]two\nthree")]}, 1000)

    assert shown.endswith("one\n##[error]two")


def test_a_log_without_an_error_mark_is_shown_to_the_end() -> None:
    assert show_logs({"failed_jobs": [job("one\ntwo")]}, 1000).endswith("one\ntwo")


def test_also_shows_the_steps_after_the_error() -> None:
    # The app did not start. Only the step after the failed one shows why.
    log = (
        "##[group]Run setup\nDownloading\n##[group]Run curl\nno answer\n##[error]exit code 7\n"
        "##[group]Run docker logs shop\nNo module named 'shop'\nPost job cleanup.\ngit version"
    )

    shown = show_logs({"failed_jobs": [job(log)]}, 1000)

    assert "Downloading" not in shown
    assert "no answer\n##[error]exit code 7\n##[group]Run docker logs shop" in shown
    assert shown.endswith("No module named 'shop'")


def test_a_second_error_does_not_hide_the_first_one() -> None:
    log = (
        "##[group]Run docker build\nCOPY failed\n##[error]exit code 1\n"
        "##[group]Run docker logs shop\nno such container\n##[error]exit code 1\nend"
    )

    assert "COPY failed" in show_logs({"failed_jobs": [job(log)]}, 1000)


def test_a_long_step_does_not_push_out_a_short_one() -> None:
    log = (
        "##[group]Run first\n" + "a\n" * 500 + "last a\n##[error]one\n"
        "##[group]Run second\nshort\n##[error]two"
    )

    shown = show_logs({"failed_jobs": [job(log)]}, 300)

    assert "last a\n##[error]one" in shown
    assert "short\n##[error]two" in shown
    assert 250 < len(shown) < 400


def test_all_failed_jobs_share_the_space() -> None:
    logs = {"failed_jobs": [job("a\n" * 500, "First"), job("b\n" * 500, "Second")]}

    shown = show_logs(logs, 400)

    assert "Job: First" in shown
    assert "Job: Second" in shown
    assert len(shown) < 600


def test_a_huge_file_does_not_push_out_the_other_changes() -> None:
    files = [
        {"path": "uv.lock", "status": "modified", "diff": "+line\n" * 5000},
        {"path": "logo.png", "status": "added", "diff": None},
        {"path": "src/app.py", "status": "modified", "diff": "+x = 1"},
    ]
    changes = {"changes": [{"commit_sha": "a" * 40, "message": "Update", "files": files}]}

    shown = show_changes(changes, 3000)

    assert "Commit aaaaaaaaaa: Update" in shown
    assert "File logo.png (added)\n(not shown)" in shown
    assert "+x = 1" in shown
