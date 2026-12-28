"""Tests for the helpers that check paths and search an archive."""

import io
import tarfile

import pytest

from build_fixer.mcp_server import code
from build_fixer.mcp_server.code import (
    holds_secrets,
    replace_file,
    search_archive,
    split_lines,
    to_url_path,
)
from build_fixer.mcp_server.errors import GitHubError, UnsafePathError


def make_archive(files: dict[str, bytes]) -> bytes:
    """Build an archive like GitHub's, with everything in one top folder."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, content in files.items():
            member = tarfile.TarInfo(f"octo-shop-c43c271/{path}")
            member.size = len(content)
            tar.addfile(member, io.BytesIO(content))
    return buffer.getvalue()


def read_archive(archive: bytes) -> dict[str, bytes]:
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            file = tar.extractfile(member)
            assert file is not None
            files[member.name.partition("/")[2]] = file.read()
    return files


def test_replaces_one_file_and_keeps_the_others() -> None:
    files = {"a.py": b"old\n", "src/a.py": b"old\n", "logo.png": b"\x00\xff"}

    changed = replace_file(make_archive(files), "src/a.py", "new \u20b9")

    # The line break at the end is put back, because read_file does not show it.
    assert read_archive(changed) == files | {"src/a.py": "new \u20b9\n".encode()}


def test_keeps_the_line_ends_of_windows() -> None:
    archive = make_archive({"a.py": b"one\r\ntwo\r\n"})

    changed = replace_file(archive, "a.py", "one\nthree")

    assert read_archive(changed) == {"a.py": b"one\r\nthree\r\n"}


def test_does_not_add_a_new_file() -> None:
    with pytest.raises(GitHubError, match="not in the repository"):
        replace_file(make_archive({"a.py": b"old\n"}), "../a.py", "new")


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "app/.env",
        ".ENV",
        ".env.production",
        "certs/server.pem",
        "a.key",
        "id_rsa",
        ".npmrc",
    ],
)
def test_knows_files_that_hold_secrets(path: str) -> None:
    assert holds_secrets(path)


@pytest.mark.parametrize(
    "path", [".env.example", "src/environment.py", "keys.py", "tests/test_env.py", "README.md", ""]
)
def test_other_files_are_fine(path: str) -> None:
    assert not holds_secrets(path)


@pytest.mark.parametrize(
    "path", ["", "/etc", "..", "../x", "a/../../b", "a/./b", "a//b", "src/", "a/.."]
)
def test_refuses_paths_that_could_lead_somewhere_else(path: str) -> None:
    with pytest.raises(UnsafePathError):
        to_url_path(path)


def test_special_characters_cannot_change_the_address() -> None:
    assert to_url_path("fix/a?b#c%2e d\\e") == "fix/a%3Fb%23c%252e%20d%5Ce"
    assert to_url_path(".github/workflows/checks.yml") == ".github/workflows/checks.yml"


def test_finds_lines_with_their_numbers() -> None:
    archive = make_archive({"src/a.py": b"one\r\n    Two()\r\n", "b.txt": b"nothing\ntwo"})

    result = search_archive(archive, "TWO", limit=10)

    assert result.matches == [("src/a.py", 2, "    Two()"), ("b.txt", 2, "two")]
    assert (result.total_matches, result.skipped_files) == (2, 0)


def test_counts_matches_that_are_not_listed() -> None:
    result = search_archive(make_archive({"a.py": b"x1\nx1\nx1"}), "x1", limit=2)

    assert (len(result.matches), result.total_matches) == (2, 3)


def test_treats_a_pattern_as_plain_text() -> None:
    result = search_archive(make_archive({"a.py": b"abc\na.c"}), "a.c", limit=10)

    assert result.matches == [("a.py", 2, "a.c")]


def test_shortens_very_long_lines() -> None:
    result = search_archive(make_archive({"a.js": b"x1" + b"y" * 5000}), "x1", limit=10)

    assert len(result.matches[0][2]) < 400


def test_skips_secret_binary_and_large_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(code, "MAX_FILE_BYTES", 10)
    archive = make_archive(
        {".env": b"find me", "image": b"find me\0", "large": b"find me" * 2, "ok": b"find me"}
    )

    result = search_archive(archive, "find me", limit=10)

    assert [path for path, _, _ in result.matches] == ["ok"]
    assert result.skipped_files == 3


def test_stops_at_a_huge_unpacked_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(code, "MAX_UNPACKED_BYTES", 1000)

    with pytest.raises(GitHubError, match="too large"):
        search_archive(make_archive({"a": b"0" * 600, "b": b"0" * 600}), "x1", limit=10)


@pytest.mark.parametrize("archive", [b"", b"not an archive", make_archive({"a": b"x" * 9999})[:60]])
def test_explains_a_broken_archive(archive: bytes) -> None:
    with pytest.raises(GitHubError, match="cannot be read"):
        search_archive(archive, "x1", limit=10)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", []), ("a", ["a"]), ("a\n", ["a"]), ("a\n\n", ["a", ""]), ("a\r\nb", ["a", "b"])],
)
def test_splits_lines_like_an_editor(text: str, expected: list[str]) -> None:
    assert split_lines(text) == expected
