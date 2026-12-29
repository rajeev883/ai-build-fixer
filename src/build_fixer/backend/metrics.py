"""Live numbers about the backend and the worker, sent to Prometheus with OpenTelemetry.

The program works the same without Prometheus: then the numbers are lost and nothing else happens.
Everything that must not be lost, such as the costs, is in the database.
"""

import logging
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from typing import Literal

from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.metrics import CallbackOptions, Observation
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

from build_fixer.backend.errors import DatabaseError

# The Prometheus that compose.yaml starts
DEFAULT_METRICS_URL = "http://127.0.0.1:9090/api/v1/otlp/v1/metrics"
SEND_EVERY_MS = 15_000
# Short, because the program also waits for this when it stops.
SEND_TIMEOUT_SECONDS = 2

MessageResult = Literal["saved", "ignored", "refused", "failed"]
MESSAGE_RESULTS: tuple[MessageResult, ...] = ("saved", "ignored", "refused", "failed")


class Metrics:
    """One for each program. Without a reader the numbers go nowhere, as in most tests."""

    def __init__(self, program: str, reader: MetricReader | None = None) -> None:
        # A new ID for each start, so Prometheus does not mix up two counts that begin at zero.
        resource = Resource.create(
            {"service.name": program, "service.instance.id": str(uuid.uuid4())}
        )
        self._provider = MeterProvider(
            metric_readers=[reader] if reader else [],
            resource=resource,
            shutdown_on_exit=False,
        )
        self._meter = self._provider.get_meter("build_fixer")
        self._meter.create_observable_gauge(
            "build_fixer.up",
            callbacks=[lambda _: [Observation(1)]],
            description="1 while the program is running",
        )
        self._messages = self._meter.create_counter(
            "build_fixer.messages", description="Messages from GitHub, by what we did with them"
        )

    def send(self) -> bool:
        """Send the numbers now. False means that nobody took them."""
        return self._provider.force_flush(timeout_millis=SEND_TIMEOUT_SECONDS * 1000)

    def close(self) -> None:
        """Send the numbers one last time and stop."""
        self._provider.shutdown(timeout_millis=SEND_TIMEOUT_SECONDS * 1000)

    def expect_messages(self) -> None:
        """Start every count at zero. Prometheus can only see a change from a known number."""
        for result in MESSAGE_RESULTS:
            self._messages.add(0, {"result": result})

    def count_message(self, result: MessageResult) -> None:
        self._messages.add(1, {"result": result})

    def watch_jobs(self, count_jobs: Callable[[], dict[str, int]]) -> None:
        """Ask the database before each sending how many jobs have which status."""
        answers = True

        def jobs(_: CallbackOptions) -> Iterable[Observation]:
            nonlocal answers
            try:
                counts = count_jobs()
            except DatabaseError:
                answers = False
                return []
            answers = True
            return [Observation(count, {"status": status}) for status, count in counts.items()]

        # OpenTelemetry asks in this order, so the second one knows the result of the first.
        self._meter.create_observable_gauge(
            "build_fixer.jobs", callbacks=[jobs], description="Jobs in the database, by status"
        )
        self._meter.create_observable_gauge(
            "build_fixer.database.up",
            callbacks=[lambda _: [Observation(int(answers))]],
            description="1 if the database answered the last question",
        )

    def watch_worker(self, clock: Callable[[], float] = time.monotonic) -> "JobClock":
        job_clock = JobClock(clock)
        self._meter.create_observable_gauge(
            "build_fixer.job.running",
            callbacks=[lambda _: [Observation(job_clock.seconds())]],
            unit="s",
            description="How long the current job has been running. 0 without a job",
        )
        return job_clock


class JobClock:
    """Knows how long the current job has been running."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._start: float | None = None

    @contextmanager
    def running(self) -> Iterator[None]:
        self._start = self._clock()
        try:
            yield
        finally:
            self._start = None

    def seconds(self) -> float:
        # Another thread asks, so the start can disappear between two lines.
        start = self._start
        return 0.0 if start is None else self._clock() - start


def start_metrics(program: str, url: str) -> Metrics:
    # Without Prometheus, these would print an error every 15 seconds.
    logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)
    exporter = OTLPMetricExporter(endpoint=url, timeout=SEND_TIMEOUT_SECONDS)
    reader = PeriodicExportingMetricReader(
        exporter,
        export_interval_millis=SEND_EVERY_MS,
        export_timeout_millis=SEND_TIMEOUT_SECONDS * 1000,
    )
    return Metrics(program, reader)
