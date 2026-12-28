"""The queue on a real PostgreSQL. Run it with: pytest -m database

Every test makes a new database and deletes it at the end, so real jobs are never touched.
"""

import os
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.settings import DEFAULT_DATABASE_URL
from build_fixer.backend.webhook import Job

pytestmark = pytest.mark.database

URL = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
PASSWORD = os.environ.get("DATABASE_PASSWORD", "")
JOB = Job(repository="octo/shop", run_id=52233996492, run_attempt=1)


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
