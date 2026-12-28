"""The queue: a table in PostgreSQL with one row for each failed build."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg

from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.webhook import Job

# GitHub waits only 10 seconds for our answer, so we give up earlier.
CONNECT_TIMEOUT_SECONDS = 4
STATEMENT_TIMEOUT_MS = 4000

# UNIQUE makes the database itself refuse a second job for the same build, also when two
# messages arrive at the same moment. A build that a person starts again has a new attempt.
CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS jobs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    repository text NOT NULL,
    run_id bigint NOT NULL,
    run_attempt integer NOT NULL,
    status text NOT NULL DEFAULT 'waiting',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (repository, run_id, run_attempt)
)
"""

# The values travel separately from the SQL text, so they can never become a command.
ADD_JOB = """
INSERT INTO jobs (repository, run_id, run_attempt)
VALUES (%s, %s, %s)
ON CONFLICT (repository, run_id, run_attempt) DO NOTHING
"""


class JobQueue:
    def __init__(self, database_url: str, password: str) -> None:
        self._database_url = database_url
        self._password = password

    def prepare(self) -> None:
        """Create the table if it is not there yet."""
        with self._connect() as connection:
            connection.execute(CREATE_TABLE)

    def add(self, job: Job) -> bool:
        """Save the job. False means that this build already has one."""
        with self._connect() as connection:
            cursor = connection.execute(ADD_JOB, (job.repository, job.run_id, job.run_attempt))
            return cursor.rowcount == 1

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection[tuple[Any, ...]]]:
        """One connection for one task. It saves at the end, or undoes everything on an error."""
        try:
            with psycopg.connect(
                self._database_url,
                password=self._password,
                connect_timeout=CONNECT_TIMEOUT_SECONDS,
                options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
            ) as connection:
                yield connection
        except psycopg.Error as error:
            # The original text can contain the address of the database.
            raise DatabaseError(
                "The database did not answer as expected. "
                "Check that it is running and that DATABASE_PASSWORD is right."
            ) from error
