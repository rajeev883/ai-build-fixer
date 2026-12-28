from build_fixer.mcp_server.pull_request import write_body


def body(*, cause: str = "Cause", log_lines: tuple[str, ...] = ("E assert 0 == 1",)) -> str:
    return write_body(
        run_url="https://github.com/octo/shop/actions/runs/7",
        cause=cause,
        summary="Summary",
        log_lines=log_lines,
        tests_before="2 failed",
        tests_after="2 passed",
    )


def test_shows_everything_a_person_needs() -> None:
    text = body()

    assert "https://github.com/octo/shop/actions/runs/7" in text
    assert "A person must review it" in text
    assert "`Cause`" in text
    assert "```text\nE assert 0 == 1\n```" in text
    assert "| Without the fix | `2 failed` |" in text
    assert "| With the fix | `2 passed` |" in text


def test_text_from_the_model_cannot_leave_its_code_marks() -> None:
    text = body(cause="It broke.` @octocat\n\n![x](https://evil.example/a.png) `")

    assert "`It broke.' @octocat ![x](https://evil.example/a.png) '`" in text


def test_log_lines_cannot_close_their_block() -> None:
    text = body(log_lines=("```", "@octocat"))

    assert "````text\n```\n@octocat\n````" in text


def test_a_secret_is_removed_and_the_code_mark_stays_closed() -> None:
    text = body(cause="The value is password=hunter2-test", log_lines=("token=abc-test",))

    assert "`The value is password=[REMOVED]`" in text
    assert "```text\ntoken=[REMOVED]\n```" in text
    assert "hunter2-test" not in text
