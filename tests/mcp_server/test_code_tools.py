"""Tests for read_file, search_code and get_recent_changes, through a real MCP client."""

import base64
from typing import Any

import httpx2
import pytest
from harness import DATA, REPOSITORY, Harness, text
from test_code import make_archive

from build_fixer.mcp_server import server as server_module

pytestmark = pytest.mark.anyio

SHA = "c43c2710557dcdadf3a95e0b3459bf72c189bccf"
COMMIT = (DATA / "commit.json").read_bytes()
ARCHIVE_ADDRESS = "https://code.example.com/archive.tar.gz"


def file_answer(content: bytes, **changes: Any) -> httpx2.Response:
    answer = {
        "type": "file",
        "encoding": "base64",
        "content": base64.encodebytes(content).decode(),
    }
    return httpx2.Response(200, json=answer | changes)


async def test_reads_a_part_of_a_file(harness: Harness) -> None:
    harness.answer = lambda request: file_answer(b"one\ntwo\n  three\nfour\n")

    result = await harness.call(
        "read_file",
        {
            "repository": REPOSITORY,
            "path": "src/a b.py",
            "ref": SHA,
            "first_line": 2,
            "max_lines": 2,
        },
    )

    assert result.structured_content == {
        "repository": REPOSITORY,
        "path": "src/a b.py",
        "first_line": 2,
        "total_lines": 4,
        "is_cut": True,
        "secrets_removed": False,
        "text": "two\n  three",
    }
    [request] = harness.requests
    assert request.url.raw_path.decode() == (f"/repos/{REPOSITORY}/contents/src/a%20b.py?ref={SHA}")


async def test_reads_a_whole_file_and_does_not_change_code(harness: Harness) -> None:
    harness.answer = lambda request: file_answer(b"token = load_token()\n")

    result = await harness.call("read_file", {"repository": REPOSITORY, "path": "a.py"})

    assert result.structured_content is not None
    assert result.structured_content["text"] == "token = load_token()"
    assert result.structured_content["is_cut"] is False


async def test_cuts_long_text_only_between_lines(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server_module, "MAX_TEXT_CHARACTERS", 10)
    harness.answer = lambda request: file_answer(b"1234\n5678\n9\n")

    result = await harness.call("read_file", {"repository": REPOSITORY, "path": "a.py"})

    assert result.structured_content is not None
    assert result.structured_content["text"] == "1234\n5678"
    assert result.structured_content["is_cut"] is True


async def test_lists_the_top_folder(harness: Harness) -> None:
    entries = [{"name": "src", "type": "dir"}, {"name": "README.md", "type": "file"}]
    harness.answer = lambda request: httpx2.Response(200, json={"type": "dir", "entries": entries})

    result = await harness.call("read_file", {"repository": REPOSITORY, "path": ""})

    assert result.structured_content is not None
    assert result.structured_content["text"] == "src/\nREADME.md"
    assert harness.requests[0].url.path == f"/repos/{REPOSITORY}/contents"


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (file_answer(b"\0\1"), "not a text file"),
        (file_answer(b"", encoding="none"), "larger than 1 MB"),
        (httpx2.Response(200, json={"type": "submodule"}), "not a file or a folder"),
        (httpx2.Response(404), "did not find this"),
    ],
)
async def test_explains_files_it_cannot_read(
    harness: Harness, answer: httpx2.Response, expected: str
) -> None:
    harness.answer = lambda request: answer

    result = await harness.call("read_file", {"repository": REPOSITORY, "path": "a"})

    assert result.is_error
    assert expected in text(result)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("read_file", {"path": "../../someone/else/contents/a.py"}),
        ("read_file", {"path": "config/.env"}),
        ("search_code", {"text": "x1", "ref": "../../../someone/else/tarball"}),
        ("read_file", {"path": "a.py", "repository": "someone/else"}),
        ("search_code", {"text": "x1", "repository": "someone/else"}),
        ("get_recent_changes", {"repository": "someone/else"}),
    ],
)
async def test_refuses_unsafe_calls_without_asking_github(
    harness: Harness, tool: str, arguments: dict[str, Any]
) -> None:
    result = await harness.call(tool, {"repository": REPOSITORY} | arguments)

    assert result.is_error
    assert harness.requests == []
    assert [entry["outcome"] for entry in harness.audit_entries()] == ["refused"]


async def test_searches_the_code_of_one_commit(harness: Harness) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url == ARCHIVE_ADDRESS:
            return httpx2.Response(200, content=make_archive({"src/a.py": b"a\nif x > 1:\n"}))
        return httpx2.Response(302, headers={"Location": ARCHIVE_ADDRESS})

    harness.answer = answer

    result = await harness.call(
        "search_code", {"repository": REPOSITORY, "text": "X >", "ref": SHA}
    )

    assert result.structured_content == {
        "repository": REPOSITORY,
        "total_matches": 1,
        "matches": [{"path": "src/a.py", "line_number": 2, "line": "if x > 1:"}],
        "skipped_files": 0,
    }
    first, second = harness.requests
    assert first.url.path == f"/repos/{REPOSITORY}/tarball/{SHA}"
    assert "Authorization" not in second.headers


async def test_search_explains_an_unknown_ref(harness: Harness) -> None:
    harness.answer = lambda request: (
        httpx2.Response(404)
        if request.url == ARCHIVE_ADDRESS
        else httpx2.Response(302, headers={"Location": ARCHIVE_ADDRESS})
    )

    result = await harness.call(
        "search_code", {"repository": REPOSITORY, "text": "x1", "ref": "nope"}
    )

    assert result.is_error
    assert "did not find this" in text(result)


@pytest.mark.parametrize("search", ["", "x", "   ", "one\ntwo"])
async def test_search_needs_a_real_text(harness: Harness, search: str) -> None:
    result = await harness.call("search_code", {"repository": REPOSITORY, "text": search})

    assert result.is_error
    assert harness.requests == []


def answer_with_commit(request: httpx2.Request) -> httpx2.Response:
    if request.url.path == f"/repos/{REPOSITORY}/commits":
        return httpx2.Response(200, json=[{"sha": SHA}])
    if request.url.path == f"/repos/{REPOSITORY}/commits/{SHA}":
        return httpx2.Response(200, content=COMMIT)
    return httpx2.Response(404)


async def test_shows_the_change_that_broke_the_build(harness: Harness) -> None:
    harness.answer = answer_with_commit

    result = await harness.call(
        "get_recent_changes", {"repository": REPOSITORY, "ref": SHA, "limit": 1}
    )

    assert result.structured_content is not None
    [change] = result.structured_content["changes"]
    assert change["commit_sha"] == SHA
    assert change["message"].startswith("Change when the discount starts")
    [file] = change["files"]
    assert (file["path"], file["is_cut"]) == ("src/sample_shop/pricing.py", False)
    assert "+    if subtotal > settings.discount_from_paise:" in file["diff"].splitlines()
    assert dict(harness.requests[0].url.params) == {"per_page": "1", "sha": SHA}


async def test_limits_diffs_and_hides_secret_files(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server_module, "MAX_TEXT_CHARACTERS", 6)
    changed = {"status": "added", "additions": 1, "deletions": 0}
    details = {
        "sha": SHA,
        "commit": {"message": "m", "committer": {"date": "2026-12-28T05:45:03Z"}},
        "files": [
            changed | {"filename": ".env", "patch": "+hidden"},
            changed | {"filename": "a.py", "patch": "+123"},
            changed | {"filename": "b.py", "patch": "+456"},
            changed | {"filename": "logo.png"},
        ],
    }
    harness.answer = lambda request: (
        httpx2.Response(200, json=details)
        if request.url.path.endswith(SHA)
        else httpx2.Response(200, json=[{"sha": SHA}])
    )

    result = await harness.call("get_recent_changes", {"repository": REPOSITORY})

    assert result.structured_content is not None
    [change] = result.structured_content["changes"]
    assert [(file["diff"], file["is_cut"]) for file in change["files"]] == [
        (None, True),
        ("+123", False),
        ("+4", True),
        (None, True),
    ]
    assert "hidden" not in text(result)


# In two parts, so that no scanner takes it for a real secret
FAKE_PASSWORD = "fake-" + "pw-1"


async def test_removes_secrets_from_a_file(harness: Harness) -> None:
    content = f'user = "shop"\npassword = "{FAKE_PASSWORD}"\n'.encode()
    harness.answer = lambda request: file_answer(content)

    result = await harness.call("read_file", {"repository": REPOSITORY, "path": "a.py"})

    assert result.structured_content is not None
    assert result.structured_content["text"] == 'user = "shop"\npassword = "[REMOVED]"'
    assert result.structured_content["secrets_removed"] is True


@pytest.mark.parametrize(("search", "matches"), [("password", 1), (FAKE_PASSWORD, 0)])
async def test_the_search_does_not_tell_a_secret(
    harness: Harness, search: str, matches: int
) -> None:
    archive = make_archive({"src/a.py": f'password = "{FAKE_PASSWORD}"\n'.encode()})
    harness.answer = lambda request: (
        httpx2.Response(200, content=archive)
        if request.url == ARCHIVE_ADDRESS
        else httpx2.Response(302, headers={"Location": ARCHIVE_ADDRESS})
    )

    result = await harness.call("search_code", {"repository": REPOSITORY, "text": search})

    assert result.structured_content is not None
    assert result.structured_content["total_matches"] == matches
    assert FAKE_PASSWORD not in text(result)


async def test_removes_secrets_from_changes_and_messages(harness: Harness) -> None:
    details = {
        "sha": SHA,
        "commit": {
            "message": f"Use password={FAKE_PASSWORD}",
            "committer": {"date": "2026-12-28T05:45:03Z"},
        },
        "files": [
            {
                "filename": "a.py",
                "status": "modified",
                "additions": 1,
                "deletions": 0,
                "patch": f'+password = "{FAKE_PASSWORD}"',
            }
        ],
    }
    harness.answer = lambda request: (
        httpx2.Response(200, json=details)
        if request.url.path.endswith(SHA)
        else httpx2.Response(200, json=[{"sha": SHA}])
    )

    result = await harness.call("get_recent_changes", {"repository": REPOSITORY})

    assert result.structured_content is not None
    [change] = result.structured_content["changes"]
    assert change["message"] == "Use password=[REMOVED]"
    assert change["files"][0]["diff"] == '+password = "[REMOVED]"'
    assert change["files"][0]["is_cut"] is False
    assert FAKE_PASSWORD not in text(result)
