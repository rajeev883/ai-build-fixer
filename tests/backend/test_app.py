"""Messages to the real web server code. Only the database is replaced by a fake."""

import hashlib
import hmac

import httpx2
import pytest
from fastapi.testclient import TestClient
from helpers import REPOSITORY, failed_run, to_body

from build_fixer.backend import app as app_module
from build_fixer.backend.app import create_app
from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.webhook import Job
from build_fixer.mcp_server.allowed import AllowedRepositories

SECRET = "only-for-tests"  # noqa: S105
JOB = Job(repository=REPOSITORY, run_id=52233996492, run_attempt=1)


class FakeQueue(JobQueue):
    """Keeps the jobs in memory instead of a database."""

    def __init__(self) -> None:
        super().__init__("", "")
        self.jobs: list[Job] = []
        self.error: DatabaseError | None = None

    def add(self, job: Job) -> bool:
        if self.error is not None:
            raise self.error
        if job in self.jobs:
            return False
        self.jobs.append(job)
        return True


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(queue: FakeQueue) -> TestClient:
    allowed = AllowedRepositories([REPOSITORY])
    return TestClient(create_app(webhook_secret=SECRET, allowed=allowed, queue=queue))


def send(client: TestClient, body: bytes, *, secret: str = SECRET) -> httpx2.Response:
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": "workflow_run", "X-Hub-Signature-256": f"sha256={signature}"}
    return client.post("/webhook", content=body, headers=headers)


def test_saves_a_job_for_a_failed_build(client: TestClient, queue: FakeQueue) -> None:
    response = send(client, to_body(failed_run()))

    assert response.status_code == 202
    assert queue.jobs == [JOB]


def test_the_same_message_twice_gives_one_job(client: TestClient, queue: FakeQueue) -> None:
    send(client, to_body(failed_run()))
    response = send(client, to_body(failed_run()))

    assert response.status_code == 200
    assert response.json()["result"] == "ignored"
    assert queue.jobs == [JOB]


def test_ignores_a_build_that_passed(client: TestClient, queue: FakeQueue) -> None:
    response = send(client, to_body(failed_run(conclusion="success")))

    assert response.status_code == 200
    assert queue.jobs == []


def test_refuses_a_wrong_signature(client: TestClient, queue: FakeQueue) -> None:
    response = send(client, to_body(failed_run()), secret="wrong")  # noqa: S106

    assert response.status_code == 401
    assert queue.jobs == []


def test_refuses_a_missing_signature_before_reading_the_message(client: TestClient) -> None:
    # The body is not JSON. The answer must still be about the signature.
    response = client.post(
        "/webhook", content=b"not json", headers={"X-GitHub-Event": "workflow_run"}
    )

    assert response.status_code == 401


def test_refuses_a_signed_message_in_an_unknown_form(client: TestClient) -> None:
    assert send(client, b"not json").status_code == 400


def test_refuses_a_message_that_is_too_large(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "MAX_BODY_BYTES", 10)

    assert send(client, to_body(failed_run())).status_code == 413


def test_says_that_it_failed_if_the_database_is_down(client: TestClient, queue: FakeQueue) -> None:
    queue.error = DatabaseError("The database did not answer.")

    assert send(client, to_body(failed_run())).status_code == 503


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
