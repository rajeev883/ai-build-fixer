"""The live numbers, read directly from OpenTelemetry instead of Prometheus."""

import socket
import time

import pytest
from fastapi.testclient import TestClient
from helpers import REPOSITORY, failed_run, to_body
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, NumberDataPoint
from test_app import SECRET, FakeQueue, send

from build_fixer.backend.app import create_app
from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.metrics import DEFAULT_METRICS_URL, Metrics, start_metrics
from build_fixer.backend.settings import load_metrics_url
from build_fixer.mcp_server.allowed import AllowedRepositories


def read(reader: InMemoryMetricReader) -> dict[str, dict[str, float]]:
    """All numbers, as {name: {label: value}}."""
    data = reader.get_metrics_data()
    assert data is not None
    numbers: dict[str, dict[str, float]] = {}
    for metric in data.resource_metrics[0].scope_metrics[0].metrics:
        for point in metric.data.data_points:
            assert isinstance(point, NumberDataPoint)
            label = ",".join(str(value) for value in (point.attributes or {}).values())
            numbers.setdefault(metric.name, {})[label] = point.value
    return numbers


def test_counts_each_message_from_github_once() -> None:
    reader = InMemoryMetricReader()
    queue = FakeQueue()
    app = create_app(
        webhook_secret=SECRET,
        allowed=AllowedRepositories([REPOSITORY]),
        queue=queue,
        metrics=Metrics("backend", reader),
    )
    client = TestClient(app)
    assert read(reader)["build_fixer.messages"] == {
        "saved": 0,
        "ignored": 0,
        "refused": 0,
        "failed": 0,
    }

    send(client, to_body(failed_run()))
    send(client, to_body(failed_run()))
    send(client, to_body(failed_run()), secret="wrong")  # noqa: S106
    queue.error = DatabaseError("The database is down.")
    send(client, to_body(failed_run()))

    assert read(reader)["build_fixer.messages"] == {
        "saved": 1,
        "ignored": 1,
        "refused": 1,
        "failed": 1,
    }


def test_shows_the_jobs_and_whether_the_database_answers() -> None:
    reader = InMemoryMetricReader()
    metrics = Metrics("backend", reader)
    is_down = False

    def count_jobs() -> dict[str, int]:
        if is_down:
            raise DatabaseError("The database is down.")
        return {"waiting": 2, "running": 0}

    metrics.watch_jobs(count_jobs)
    numbers = read(reader)
    assert numbers["build_fixer.jobs"] == {"waiting": 2, "running": 0}
    assert numbers["build_fixer.database.up"] == {"": 1}

    is_down = True
    numbers = read(reader)
    # No old number: the program does not know how many jobs wait now.
    assert "build_fixer.jobs" not in numbers
    assert numbers["build_fixer.database.up"] == {"": 0}
    assert numbers["build_fixer.up"] == {"": 1}


def test_shows_how_long_the_current_job_runs() -> None:
    reader = InMemoryMetricReader()
    now = 100.0
    clock = Metrics("worker", reader).watch_worker(lambda: now)
    name = "build_fixer.job.running"
    assert read(reader)[name] == {"": 0}

    with pytest.raises(ValueError), clock.running():
        now = 142.0
        assert read(reader)[name] == {"": 42}
        raise ValueError

    assert read(reader)[name] == {"": 0}


def test_the_program_does_not_need_prometheus(capfd: pytest.CaptureFixture[str]) -> None:
    with socket.socket() as unused:
        # Nobody listens on this port.
        unused.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{unused.getsockname()[1]}/api/v1/otlp/v1/metrics"
        metrics = start_metrics("backend", url)
        metrics.count_message("saved")
        start = time.monotonic()
        metrics.close()

    assert time.monotonic() - start < 10
    assert capfd.readouterr().err == ""


def test_the_address_can_be_changed() -> None:
    assert load_metrics_url({"METRICS_URL": " "}) == DEFAULT_METRICS_URL
    assert load_metrics_url({"METRICS_URL": "http://x/y"}) == "http://x/y"
