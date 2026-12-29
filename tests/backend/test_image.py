"""The real image of the backend. Run it with: pytest -m image

It needs the database of compose.yaml, and the name of the image in BACKEND_IMAGE.
"""

import hashlib
import hmac
import os
import subprocess
import time
import uuid
from collections.abc import Iterator

import httpx2
import psycopg
import pytest
from helpers import REPOSITORY, failed_run, to_body
from psycopg.conninfo import make_conninfo
from real_database import PASSWORD, empty_database

pytestmark = pytest.mark.image

SECRET = "only-for-this-test-" + "x" * 32
START_SECONDS = 60


def docker(*arguments: str) -> str:
    done = subprocess.run(  # noqa: S603
        ["docker", *arguments],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return (done.stdout + done.stderr).strip()


@pytest.fixture
def database() -> Iterator[str]:
    with empty_database() as address:
        yield address


@pytest.fixture
def container(database: str) -> Iterator[str]:
    """The running image, with as few rights as in Kubernetes."""
    name = f"build-fixer-image-test-{uuid.uuid4().hex[:8]}"
    database_container = docker("compose", "ps", "--quiet", "database")
    networks = "{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}"
    settings = {
        "ALLOWED_REPOSITORIES": REPOSITORY,
        "GITHUB_WEBHOOK_SECRET": SECRET,
        "DATABASE_PASSWORD": PASSWORD,
        # Inside the network of compose.yaml, the database has a name of its own.
        "DATABASE_URL": make_conninfo(database, host="database"),
    }
    try:
        docker(
            "run",
            "--detach",
            f"--name={name}",
            f"--network={docker('inspect', '--format', networks, database_container)}",
            "--publish=127.0.0.1::8000",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=256m",
            *(f"--env={key}={value}" for key, value in settings.items()),
            os.environ["BACKEND_IMAGE"],
        )
        yield name
    finally:
        subprocess.run(["docker", "rm", "--force", name], check=False)  # noqa: S603, S607


@pytest.fixture
def address(container: str) -> str:
    """The address of the backend, as soon as it answers."""
    address = f"http://{docker('port', container, '8000')}"
    end = time.monotonic() + START_SECONDS
    while time.monotonic() < end:
        try:
            if httpx2.get(f"{address}/health", timeout=2).status_code == 200:
                return address
        except httpx2.TransportError:
            time.sleep(0.5)
    pytest.fail(f"The backend did not start.\n{docker('logs', container)}")


def test_saves_only_signed_messages(address: str, database: str) -> None:
    body = to_body(failed_run())
    signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()

    def send(signature: str) -> int:
        headers = {"X-GitHub-Event": "workflow_run", "X-Hub-Signature-256": signature}
        return httpx2.post(f"{address}/webhook", content=body, headers=headers).status_code

    assert send("sha256=" + "0" * 64) == 401
    assert send(signature) == 202

    with psycopg.connect(database, password=PASSWORD) as connection:
        jobs = connection.execute("SELECT repository, status FROM jobs").fetchall()
    assert jobs == [(REPOSITORY, "waiting")]


def test_the_image_does_not_run_as_root(container: str) -> None:
    assert docker("exec", container, "id", "-u") == "10001"


def test_only_our_program_is_in_the_image(container: str) -> None:
    """Above all no .env, and no tests or documents."""
    assert docker("exec", container, "ls", "-A", "/app") == ".venv"
