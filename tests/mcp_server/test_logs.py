"""Tests for the steps around remove_secrets(). A simple fake stands in for that function."""

import pytest

from build_fixer.mcp_server import logs
from build_fixer.mcp_server.logs import prepare_log


@pytest.fixture(autouse=True)
def fake_remove_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(logs, "remove_secrets", lambda text: text.replace("hunter2", "[REMOVED]"))


def test_removes_times_and_color_codes() -> None:
    raw = (
        "\ufeff2026-12-28T05:45:13.6392012Z first\r\n"
        "2026-12-28T05:45:13.6419732Z \x1b[36;1mcolor\x1b[0m\r\n"
        "2026-12-28T05:45:13.6420706Z \r\n"
        "2026-12-28T05:45:13.6420706Z     indented\r\n"
    ).encode()

    assert prepare_log(raw, last_lines=10).text == "first\ncolor\n\n    indented"


def test_finds_a_secret_with_a_color_code_inside() -> None:
    raw = b"2026-12-28T05:45:13.6392012Z hun\x1b[31mter2"

    assert prepare_log(raw, last_lines=10).text == "[REMOVED]"


def test_keeps_only_the_last_lines() -> None:
    log = prepare_log(b"one\ntwo\nthree\n", last_lines=2)

    assert (log.text, log.total_lines, log.is_cut) == ("two\nthree", 3, True)


def test_a_short_log_is_not_cut() -> None:
    log = prepare_log(b"one\ntwo\n", last_lines=2)

    assert (log.text, log.total_lines, log.is_cut) == ("one\ntwo", 2, False)


def test_removes_secrets_before_cutting(monkeypatch: pytest.MonkeyPatch) -> None:
    """If we cut first, "ter2" would be left and nobody would see that it is half a secret."""
    monkeypatch.setattr(logs, "MAX_LOG_CHARACTERS", 4)

    log = prepare_log(b"password hunter2", last_lines=10)

    assert (log.text, log.is_cut) == ("VED]", True)


def test_text_that_is_not_utf8_does_not_crash() -> None:
    assert prepare_log(b"caf\xe9", last_lines=10).text == "caf\ufffd"
