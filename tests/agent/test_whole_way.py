"""The whole way from a broken build to a pull request, with a fake GitHub, model and sandbox."""

import base64
import json
from pathlib import Path

import httpx2
import pytest
from fakes import CODE, CONFIG, RUN_ID, SHA, FakeGroq, broken_build, say
from harness import DATA, REPOSITORY, Harness
from test_graph import FIX, GOOD
from test_pull_request_tool import PEM

from build_fixer.agent.graph import explain_build
from build_fixer.agent.run import open_pull_request
from build_fixer.agent.tools import BuildTools
from build_fixer.sandbox.sandbox import SandboxRun

pytestmark = pytest.mark.anyio

URL = f"https://github.com/{REPOSITORY}/pull/9"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_from_a_broken_build_to_a_pull_request(tmp_path: Path) -> None:
    harness = Harness(tmp_path / "audit.jsonl")
    harness.app_private_key = PEM
    harness.sandbox.runs = [
        SandboxRun(
            "tests", "failed", 1, 1.0, b"E       assert 0 == 10000\n1 failed in 0.1s\n", False
        ),
        SandboxRun("tests", "passed", 0, 1.0, b"1 passed in 0.1s\n", False),
    ]
    read = broken_build()
    run = json.loads((DATA / "failed_runs.json").read_bytes())["workflow_runs"][0]
    run["head_repository"] = {"full_name": REPOSITORY}
    written: list[bytes] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix(f"/repos/{REPOSITORY}")
        if request.method == "PUT":
            written.append(base64.b64decode(json.loads(request.content)["content"]))
            return httpx2.Response(200, json={})
        if request.method == "POST" and path == "/pulls":
            made = {"number": 9, "html_url": URL, "head": {"ref": "build-fixer/run-1-a"}}
            return httpx2.Response(201, json=made)
        if request.method == "POST":
            return httpx2.Response(201, json={"token": "short-lived"})
        if path == f"/actions/runs/{RUN_ID}":
            return httpx2.Response(200, json=run)
        if path.startswith("/branches/"):
            return httpx2.Response(200, json={"commit": {"sha": SHA}})
        if path == "/installation":
            return httpx2.Response(200, json={"id": 99})
        if path == "/pulls":
            return httpx2.Response(200, json=[])
        return read(request)

    harness.answer = answer
    groq = FakeGroq(say("ready"), say(GOOD | {"file": "src/sample_shop/pricing.py"}), say(FIX))

    async with harness.connect() as client:
        tools = BuildTools(client, REPOSITORY)
        report = await open_pull_request(await explain_build(CONFIG, groq.model, tools), tools)

    assert report.no_pull_request_reason == ""
    assert report.pull_request_url == URL
    old = CODE["src/sample_shop/pricing.py"]
    assert written == [
        old.replace(
            b"if subtotal > settings.discount_from_paise:",
            b"if subtotal >= settings.discount_from_paise:",
        )
    ]
