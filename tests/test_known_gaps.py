"""Gaps in the safety rules that are not closed yet, see docs/security.md.

Each test says what should happen, so it fails today. When a gap is closed, its test passes,
pytest reports that as an error, and we must move the test to the normal ones.
"""

import base64

import httpx2
import pytest
from harness import REPOSITORY, Harness

from build_fixer.agent.config import FixLimits
from build_fixer.agent.errors import ProtectedFileError
from build_fixer.agent.fix import Edit, Fix, apply_fix
from build_fixer.agent.protected import check_protected_file
from build_fixer.mcp_server.redact import remove_secrets

LIMITS = FixLimits(max_changed_lines=20, max_file_characters=8000)


@pytest.mark.anyio
@pytest.mark.xfail(reason="gap 1: only logs are cleaned", raises=AssertionError)
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_1_removes_secrets_from_code(tmp_path_factory: pytest.TempPathFactory) -> None:
    harness = Harness(tmp_path_factory.mktemp("gap") / "audit.jsonl")
    content = base64.b64encode(b'password = "only-an-example"\n').decode()
    harness.answer = lambda _: httpx2.Response(
        200, json={"type": "file", "encoding": "base64", "content": content}
    )
    async with harness.connect() as client:
        result = await client.call_tool(
            "read_file", {"repository": REPOSITORY, "path": "src/app.py"}
        )

    assert result.structured_content is not None, result
    assert "only-an-example" not in result.structured_content["text"]


# In two parts, so that no scanner takes these examples for real keys.
@pytest.mark.xfail(reason="gap 2: unknown forms of keys", raises=AssertionError)
@pytest.mark.parametrize(
    "key",
    ["gs" + "k_" + "a1B2" * 13, "xo" + "xb-1234-abcd", "AI" + "za" + "a1" * 17, "gl" + "pat-a1b2"],
    ids=["groq", "slack", "google", "gitlab"],
)
def test_2_removes_keys_without_a_name(key: str) -> None:
    assert key not in remove_secrets(f"Using {key} now")


@pytest.mark.xfail(reason="gap 3: other words that switch a check off", raises=AssertionError)
@pytest.mark.parametrize("comment", ["# flake8: noqa", "# fmt: off"])
def test_3_refuses_to_switch_a_check_off(comment: str) -> None:
    edit = Edit(old_text="x = 1", new_text=f"{comment}\nx = 2")
    fix = Fix(can_fix=True, summary="", edits=[edit])

    assert apply_fix(fix, path="a.py", text="x = 1\n", limits=LIMITS).problems


@pytest.mark.xfail(
    reason="gap 4: more files that decide what is tested", raises=pytest.fail.Exception
)
@pytest.mark.parametrize("path", ["tests.py", "src/test.py", "setup.py", "noxfile.py"])
def test_4_protects_more_files(path: str) -> None:
    with pytest.raises(ProtectedFileError):
        check_protected_file(path)
