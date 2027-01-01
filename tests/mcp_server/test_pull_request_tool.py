"""Tests for open_fix_pull_request, through a real MCP client and with a fake GitHub."""

import base64
import json
from pathlib import Path
from typing import Any

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from harness import REPOSITORY, Harness, text
from test_code import make_archive

from build_fixer.mcp_server.settings import SettingsError, load_settings
from build_fixer.sandbox.sandbox import SandboxRun

pytestmark = pytest.mark.anyio

TOOL = "open_fix_pull_request"
SHA = "c" * 40
PATH = "src/app.py"
OLD = b"price = 1\r\n"
NEW = "price = 2"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()

FAILED = SandboxRun("tests", "failed", 1, 1.0, b"1 failed in 0.1s\n", False)
PASSED = SandboxRun("tests", "passed", 0, 1.0, b"1 passed in 0.1s\n", False)


class FakeGitHub:
    """Remembers what was sent, and can answer differently in one test."""

    def __init__(self) -> None:
        self.run: dict[str, Any] = {
            "id": 7,
            "run_attempt": 1,
            "name": "Checks",
            "display_title": "Update prices",
            "head_branch": "feature/prices",
            "head_sha": SHA,
            "event": "push",
            "created_at": "2026-12-28T13:00:00Z",
            "html_url": "https://github.com/x",
            "conclusion": "failure",
            "head_repository": {"full_name": REPOSITORY},
        }
        self.newest_commit = SHA
        self.file = OLD
        self.pull_requests: list[dict[str, Any]] = []
        self.refuse: tuple[str, int] | None = None
        self.changes: list[tuple[str, str, dict[str, Any]]] = []
        self.tokens: list[tuple[str, str]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix(f"/repos/{REPOSITORY}")
        self.tokens.append((path, request.headers.get("Authorization", "")))
        if request.method != "GET":
            content = json.loads(request.content) if request.content else {}
            self.changes.append((request.method, path, content))
        if self.refuse is not None and path.startswith(self.refuse[0]):
            return httpx2.Response(self.refuse[1], json={"message": "GitHub's own text"})
        match request.method, path:
            case "GET", "/actions/runs/7":
                return httpx2.Response(200, json=self.run)
            case "GET", "/branches/feature/prices":
                return httpx2.Response(200, json={"commit": {"sha": self.newest_commit}})
            case "GET", "/contents/src/app.py":
                file = base64.b64encode(self.file).decode()
                answer = {"type": "file", "sha": "f" * 40, "encoding": "base64", "content": file}
                return httpx2.Response(200, json=answer)
            case "GET", "/installation":
                return httpx2.Response(200, json={"id": 99})
            case "POST", "/app/installations/99/access_tokens":
                return httpx2.Response(201, json={"token": "short-lived"})
            case "GET", "/pulls":
                return httpx2.Response(200, json=self.pull_requests)
            case "POST", "/git/refs":
                return httpx2.Response(201, json={})
            case "PUT", "/contents/src/app.py":
                return httpx2.Response(200, json={})
            case "POST", "/pulls":
                return httpx2.Response(201, json=pull_request(4, "build-fixer/run-7-new"))
            case "DELETE", "/installation/token":
                return httpx2.Response(204)
            case _ if path.startswith("/tarball/"):
                return httpx2.Response(200, content=make_archive({PATH: OLD}))
        raise AssertionError(f"Unexpected request: {request.method} {path}")


def pull_request(number: int, branch: str) -> dict[str, Any]:
    return {
        "number": number,
        "html_url": f"https://github.com/{REPOSITORY}/pull/{number}",
        "head": {"ref": branch},
    }


@pytest.fixture
def github(harness: Harness) -> FakeGitHub:
    fake = FakeGitHub()
    harness.answer = fake
    harness.app_private_key = PEM
    harness.sandbox.runs = [FAILED, PASSED]
    return fake


async def open_fix(
    harness: Harness, *, tested: str = NEW, sent: str = NEW, path: str = PATH, prove: bool = True
) -> Any:
    """Test the change in the sandbox and then ask for the pull request, in the same session."""
    async with harness.connect() as client:
        if prove:
            commit = {"repository": REPOSITORY, "ref": SHA}
            await client.call_tool("run_tests_in_sandbox", commit)
            change = {"path": PATH, "text": tested}
            await client.call_tool("run_tests_in_sandbox", commit | {"changed_file": change})
        return await client.call_tool(
            TOOL,
            {
                "repository": REPOSITORY,
                "run_id": 7,
                "changed_file": {"path": path, "text": sent},
                "cause": "The price is wrong.",
                "summary": "It sets the right price.",
                "log_lines": ["E assert 1 == 2"],
                "tests_before": "1 failed",
                "tests_after": "1 passed",
            },
        )


async def test_opens_a_pull_request_on_a_new_branch(harness: Harness, github: FakeGitHub) -> None:
    result = await open_fix(harness)

    assert result.structured_content == {
        "repository": REPOSITORY,
        "number": 4,
        "url": f"https://github.com/{REPOSITORY}/pull/4",
        "is_new": True,
    }
    # This list is complete: nothing is merged, and no existing branch is changed.
    [token, branch, file, opened, deleted] = github.changes
    assert token == (
        "POST",
        "/app/installations/99/access_tokens",
        {
            "repositories": ["build-fixer-sample-app"],
            "permissions": {"contents": "write", "pull_requests": "write"},
        },
    )
    assert branch[:2] == ("POST", "/git/refs")
    assert branch[2]["sha"] == SHA
    name = branch[2]["ref"].removeprefix("refs/heads/")
    assert name.startswith("build-fixer/run-7-")
    assert file[:2] == ("PUT", "/contents/src/app.py")
    assert file[2]["branch"] == name
    assert file[2]["sha"] == "f" * 40
    # The line ends of Windows are kept.
    assert base64.b64decode(file[2]["content"]) == b"price = 2\r\n"
    assert opened[:2] == ("POST", "/pulls")
    assert (opened[2]["head"], opened[2]["base"]) == (name, "feature/prices")
    assert "The price is wrong." in opened[2]["body"]
    assert deleted[:2] == ("DELETE", "/installation/token")


async def test_reads_with_one_key_and_writes_with_another(
    harness: Harness, github: FakeGitHub
) -> None:
    await open_fix(harness)

    used = dict(github.tokens)
    assert used["/actions/runs/7"] == "Bearer test-value"
    assert used["/git/refs"] == used["/contents/src/app.py"] == "Bearer short-lived"
    signed = used["/installation"].removeprefix("Bearer ")
    claims = jwt.decode(signed, KEY.public_key(), algorithms=["RS256"])
    assert claims["iss"] == "12345"
    assert claims["exp"] - claims["iat"] <= 600


async def test_does_not_open_a_second_pull_request(harness: Harness, github: FakeGitHub) -> None:
    github.pull_requests = [
        pull_request(2, "build-fixer/run-77-abc"),
        pull_request(3, "build-fixer/run-7-abc"),
    ]

    result = await open_fix(harness)

    assert result.structured_content["number"] == 3
    assert result.structured_content["is_new"] is False
    assert [path for _, path, _ in github.changes] == [
        "/app/installations/99/access_tokens",
        "/installation/token",
    ]


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"prove": False}, id="never tested"),
        pytest.param({"sent": "price = 3"}, id="another change was tested"),
    ],
)
async def test_refuses_a_change_that_is_not_proven(
    harness: Harness, github: FakeGitHub, changes: dict[str, Any]
) -> None:
    result = await open_fix(harness, **changes)

    assert "has not shown" in text(result)
    assert github.changes == []
    assert harness.audit_entries()[-1]["outcome"] == "refused"


@pytest.mark.parametrize(
    "runs",
    [
        pytest.param([PASSED, PASSED], id="the tests never failed"),
        pytest.param([FAILED, FAILED], id="the fix does not work"),
    ],
)
async def test_refuses_when_the_tests_prove_nothing(
    harness: Harness, github: FakeGitHub, runs: list[SandboxRun]
) -> None:
    harness.sandbox.runs = list(runs)

    assert "has not shown" in text(await open_fix(harness))
    assert github.changes == []


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"conclusion": "success"}, "not a failed build any more"),
        ({"head_repository": {"full_name": "stranger/copy"}}, "another repository"),
        ({"head_repository": None}, "another repository"),
        ({"head_branch": "build-fixer/run-1-abc"}, "a fix of the agent"),
        ({"head_branch": None}, "no branch"),
    ],
)
async def test_refuses_builds_that_must_not_get_one(
    harness: Harness, github: FakeGitHub, changes: dict[str, Any], message: str
) -> None:
    github.run |= changes

    assert message in text(await open_fix(harness))
    assert github.changes == []


async def test_refuses_when_the_branch_has_newer_commits(
    harness: Harness, github: FakeGitHub
) -> None:
    github.newest_commit = "d" * 40

    assert "newer commits" in text(await open_fix(harness))
    assert github.changes == []


async def test_refuses_protected_files_before_asking_github(
    harness: Harness, github: FakeGitHub
) -> None:
    result = await open_fix(harness, path=".github/workflows/checks.yml", prove=False)

    assert "protected folder" in text(result)
    assert harness.requests == []


async def test_refuses_a_file_that_would_be_damaged(harness: Harness, github: FakeGitHub) -> None:
    github.file = b"name = '\xe9'\n"

    assert "not UTF-8" in text(await open_fix(harness))
    assert github.changes == []


async def test_refuses_a_text_without_its_secret(harness: Harness, github: FakeGitHub) -> None:
    result = await open_fix(harness, sent='password = "[REMOVED]"')

    assert "it is damaged" in text(result)
    assert github.changes == []


async def test_refuses_without_the_app(harness: Harness, github: FakeGitHub) -> None:
    harness.app_private_key = None

    assert "The GitHub App is not set up" in text(await open_fix(harness))
    assert github.changes == []


@pytest.mark.parametrize(
    ("path", "status", "message"),
    [
        ("/installation", 401, "Check GITHUB_APP_ID"),
        ("/installation", 404, "not installed"),
        ("/app/installations", 422, "missing a permission"),
        ("/git/refs", 403, "missing a permission"),
        ("/contents/src/app.py", 500, "Try again later"),
    ],
)
async def test_explains_problems_with_github(
    harness: Harness, github: FakeGitHub, path: str, status: int, message: str
) -> None:
    github.refuse = (path, status)

    result = await open_fix(harness)

    assert message in text(result)
    assert "GitHub's own text" not in text(result)


def test_reads_the_key_of_the_app_and_never_prints_it(tmp_path: Path) -> None:
    key = tmp_path / "app.pem"
    key.write_text(PEM)
    settings = load_settings(
        {
            "ALLOWED_REPOSITORIES": "octo/shop",
            "GITHUB_APP_ID": "12345",
            "GITHUB_APP_PRIVATE_KEY_PATH": str(key),
        }
    )

    assert settings.app_private_key == PEM
    assert "PRIVATE KEY" not in repr(settings)


@pytest.mark.parametrize(
    ("app_id", "file", "message"),
    [
        ("12345", None, "both"),
        ("", "app.pem", "both"),
        ("12345", "missing.pem", "Cannot read"),
        ("12345", "app.pem", "not a private key"),
    ],
)
def test_explains_a_wrong_setting_of_the_app(
    tmp_path: Path, app_id: str, file: str | None, message: str
) -> None:
    (tmp_path / "app.pem").write_text("something else")
    environment = {
        "ALLOWED_REPOSITORIES": "octo/shop",
        "GITHUB_APP_ID": app_id,
        "GITHUB_APP_PRIVATE_KEY_PATH": str(tmp_path / file) if file else "",
    }

    with pytest.raises(SettingsError, match=message):
        load_settings(environment)
