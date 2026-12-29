"""The queue on a real PostgreSQL. Run it with: pytest -m database

Every test makes a new database and deletes it at the end, so real jobs are never touched.
"""

import os
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import LiteralString

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.jobs import JobQueue, TakenJob
from build_fixer.backend.meter import Outcome, Spent
from build_fixer.backend.settings import DEFAULT_DATABASE_URL
from build_fixer.backend.webhook import Job

pytestmark = pytest.mark.database

URL = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
PASSWORD = os.environ.get("DATABASE_PASSWORD", "")
JOB = Job(repository="octo/shop", run_id=52233996492, run_attempt=1)
SPENT = Spent(Outcome.CAUSE_ONLY, "a-model", 3, 1000, 100, Decimal("0.000401"), 12.5)


@pytest.fixture
def database() -> Iterator[str]:
    """The address of an empty database."""
    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(URL, password=PASSWORD, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        yield make_conninfo(URL, dbname=name)
        connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture
def queue(database: str) -> JobQueue:
    queue = JobQueue(database, PASSWORD)
    queue.prepare()
    return queue


def rows(database: str) -> list[tuple[object, ...]]:
    with psycopg.connect(database, password=PASSWORD) as connection:
        return connection.execute(
            "SELECT repository, run_id, run_attempt, status FROM jobs ORDER BY id"
        ).fetchall()


def test_saves_a_job_that_waits(database: str, queue: JobQueue) -> None:
    assert queue.add(JOB) is True
    assert rows(database) == [("octo/shop", 52233996492, 1, "waiting")]


def test_the_same_build_gets_one_job(database: str, queue: JobQueue) -> None:
    assert queue.add(JOB) is True
    assert queue.add(JOB) is False
    assert len(rows(database)) == 1


def test_a_new_attempt_of_the_build_gets_a_new_job(database: str, queue: JobQueue) -> None:
    queue.add(JOB)

    assert queue.add(Job(repository="octo/shop", run_id=52233996492, run_attempt=2)) is True
    assert len(rows(database)) == 2


def test_eight_messages_at_the_same_moment_give_one_job(database: str, queue: JobQueue) -> None:
    with ThreadPoolExecutor(8) as threads:
        results = list(threads.map(queue.add, [JOB] * 8))

    assert results.count(True) == 1
    assert len(rows(database)) == 1


def test_starting_again_keeps_the_jobs(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    queue.prepare()

    assert len(rows(database)) == 1


def test_a_wrong_password_gives_a_clear_error_without_the_password(database: str) -> None:
    with pytest.raises(DatabaseError) as caught:
        JobQueue(database, "wrong-password").prepare()

    assert "DATABASE_PASSWORD" in str(caught.value)
    assert "wrong-password" not in str(caught.value)


def change(database: str, command: LiteralString) -> None:
    with psycopg.connect(database, password=PASSWORD) as connection:
        connection.execute(command)


def result(database: str) -> tuple[object, ...]:
    with psycopg.connect(database, password=PASSWORD) as connection:
        row = connection.execute("SELECT status, tries, report, error FROM jobs").fetchone()
        assert row is not None
        return row


def take(queue: JobQueue) -> TakenJob:
    job = queue.take()
    assert job is not None
    return job


def test_takes_the_oldest_job_first_and_each_job_once(queue: JobQueue) -> None:
    queue.add(JOB)
    queue.add(Job(repository="octo/shop", run_id=8, run_attempt=1))

    assert [take(queue).run_id, take(queue).run_id] == [52233996492, 8]
    assert queue.take() is None


def test_eight_workers_never_take_the_same_job(queue: JobQueue) -> None:
    for number in range(1, 6):
        queue.add(Job(repository="octo/shop", run_id=number, run_attempt=1))

    with ThreadPoolExecutor(8) as threads:
        taken = list(threads.map(lambda _: queue.take(), range(8)))

    assert sorted(job.run_id for job in taken if job is not None) == [1, 2, 3, 4, 5]


def test_saves_the_report(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    queue.finish(take(queue), "The report", SPENT)

    assert result(database) == ("done", 1, "The report", None)
    assert queue.take() is None


def test_a_failed_job_waits_and_gets_one_more_try(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    queue.fail(take(queue), "Groq is busy.", 300, SPENT)

    assert result(database) == ("waiting", 1, None, "Groq is busy.")
    assert queue.take() is None

    change(database, "UPDATE jobs SET run_after = now()")
    queue.fail(take(queue), "Groq is busy.", 0, SPENT)

    assert result(database) == ("failed", 2, None, "Groq is busy.")
    assert queue.take() is None


def test_some_errors_get_no_other_try(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    queue.fail(take(queue), "The cost limit is reached.", None, SPENT)

    assert result(database) == ("failed", 1, None, "The cost limit is reached.")


def test_a_job_that_was_left_behind_gets_one_more_try(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    first = take(queue)
    change(database, "UPDATE jobs SET started_at = now() - interval '31 minutes'")
    second = take(queue)

    assert (second.id, second.tries) == (first.id, 2)
    # The first worker comes back after all. The job belongs to the second one now.
    queue.finish(first, "Too late", SPENT)
    assert result(database) == ("running", 2, None, None)

    change(database, "UPDATE jobs SET started_at = now() - interval '31 minutes'")
    assert queue.take() is None
    assert result(database) == ("failed", 2, None, "The worker stopped during this job.")


def test_remembers_since_when_it_watches(queue: JobQueue) -> None:
    assert queue.watch("octo/shop") == queue.watch("octo/shop")


def test_adds_up_what_the_tries_have_used(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    queue.fail(take(queue), "Groq is busy.", 0, SPENT)
    queue.finish(take(queue), "The report", SPENT)
    change(database, "UPDATE tries SET finished_at = now() - interval '2 days' WHERE try_number=1")

    everything = queue.total(None)
    assert (everything.tries, everything.model_calls, everything.tokens) == (2, 6, 2200)
    assert everything.cost_usd == Decimal("0.000802")
    assert queue.total(datetime.now(UTC) - timedelta(days=1)).tries == 1
    assert [one.try_number for one in queue.last_tries(10)] == [2, 1]
    assert len(queue.last_tries(1)) == 1


def test_without_any_try_the_sum_is_zero(queue: JobQueue) -> None:
    total = queue.total(None)

    assert (total.tries, total.tokens, total.cost_usd) == (0, 0, Decimal(0))


def test_a_worker_that_comes_too_late_still_saves_its_cost(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    first = take(queue)
    change(database, "UPDATE jobs SET started_at = now() - interval '31 minutes'")
    take(queue)
    queue.finish(first, "Too late", SPENT)

    assert result(database) == ("running", 2, None, None)
    assert queue.total(None).cost_usd == SPENT.cost_usd


def test_a_database_from_before_this_table_keeps_its_jobs(database: str, queue: JobQueue) -> None:
    queue.add(JOB)
    change(database, "DROP TABLE tries")
    queue.prepare()
    queue.finish(take(queue), "The report", SPENT)

    assert result(database)[0] == "done"
    assert queue.total(None).tries == 1


def test_counts_the_jobs_by_status(queue: JobQueue) -> None:
    queue.add(JOB)

    assert queue.count() == {"waiting": 1, "running": 0, "done": 0, "failed": 0}
