"""The real Prometheus, Grafana and PostgreSQL. Run it with: pytest -m monitoring

It needs all three running, and it is made for the check on GitHub: it adds a job to the database.
"""

import json
import os
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import psycopg
import pytest

from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.meter import Outcome, Spent
from build_fixer.backend.metrics import DEFAULT_METRICS_URL, start_metrics
from build_fixer.backend.settings import DEFAULT_DATABASE_URL
from build_fixer.backend.webhook import Job

pytestmark = pytest.mark.monitoring

GRAFANA = "http://localhost:3000"
PROMETHEUS = "http://127.0.0.1:9090"
PAGE = Path(__file__).parents[2] / "infra/monitoring/grafana/pages/build-fixer.json"
PANELS = [panel for panel in json.loads(PAGE.read_bytes())["panels"] if panel["targets"]]
READER_URL = DEFAULT_DATABASE_URL.replace("build_fixer@", "monitoring@")


@pytest.fixture(scope="module", autouse=True)
def numbers() -> None:
    """One finished job in the database, and live numbers from both programs in Prometheus."""
    queue = JobQueue(DEFAULT_DATABASE_URL, os.environ["DATABASE_PASSWORD"])
    queue.prepare()
    queue.add(Job("octo/shop", time.time_ns(), 1))
    job = queue.take()
    assert job is not None
    queue.finish(
        job, "", Spent(Outcome.TESTED_FIX, "a-model", 3, 1000, 100, Decimal("0.0038"), 12.5)
    )

    backend = start_metrics("backend", DEFAULT_METRICS_URL)
    backend.watch_jobs(queue.count)
    backend.expect_messages()
    worker = start_metrics("worker", DEFAULT_METRICS_URL)
    worker.watch_worker()
    assert backend.send()
    # Prometheus needs two numbers with some time between them to see a change.
    time.sleep(1)
    backend.count_message("saved")
    backend.close()
    worker.close()


@pytest.mark.parametrize("panel", PANELS, ids=lambda panel: panel["title"])
def test_every_picture_gets_its_numbers(panel: dict[str, Any]) -> None:
    # Grafana's own page fills in these names. The check has to do it here.
    question = json.dumps(panel["targets"]).replace("${__timezone}", "Asia/Kolkata")
    question = question.replace("$__range", "7d")
    response = httpx2.post(
        f"{GRAFANA}/api/ds/query",
        json={"from": "now-7d", "to": "now", "queries": json.loads(question)},
        timeout=20,
    )

    answer = response.json()["results"]["A"]
    assert answer.get("error") is None, answer
    assert any(values for frame in answer["frames"] for values in frame["data"]["values"])


def test_nobody_can_change_the_page_without_signing_in() -> None:
    page = {"dashboard": {"title": "New"}, "overwrite": True}
    assert httpx2.post(f"{GRAFANA}/api/dashboards/db", json=page).status_code in (401, 403)


@pytest.mark.parametrize(
    "command",
    [
        "SELECT report FROM jobs",
        "SELECT error FROM jobs",
        "SELECT * FROM watched",
        "DELETE FROM tries",
        "UPDATE jobs SET status = 'done'",
        "CREATE TABLE new_table (id int)",
        "CREATE ROLE another",
    ],
)
def test_the_user_of_grafana_can_only_read_numbers(command: str) -> None:
    password = os.environ["MONITORING_PASSWORD"]
    with psycopg.connect(READER_URL, password=password, autocommit=True) as connection:
        # Everybody can switch this off for themselves, so it is not the real protection.
        connection.execute("SET default_transaction_read_only = off")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(command.encode())


def test_the_warnings_are_loaded_and_correct() -> None:
    # Prometheus checks the rules every 15 seconds. Before the first time, they are "unknown".
    for _ in range(30):
        groups = httpx2.get(f"{PROMETHEUS}/api/v1/rules").json()["data"]["groups"]
        health = [rule["health"] for rule in groups[0]["rules"]]
        if "unknown" not in health:
            break
        time.sleep(1)
    assert health == ["ok"] * 4

    folder = "/etc/prometheus"
    command = ["docker", "compose", "run", "--rm", "--no-deps", "-T"]
    command += ["-v", "./infra/monitoring/alerts_test.yml:/etc/prometheus/alerts_test.yml:ro"]
    command += ["--entrypoint", "/bin/promtool", "prometheus"]
    command += ["test", "rules", f"{folder}/alerts_test.yml"]
    # A fixed command without any text from outside
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)  # noqa: S603
    assert result.returncode == 0, result.stdout + result.stderr
