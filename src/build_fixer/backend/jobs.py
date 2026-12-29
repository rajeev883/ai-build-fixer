"""The queue: a table in PostgreSQL with one row for each failed build."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import class_row

from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.meter import Spent
from build_fixer.backend.webhook import Job

# GitHub waits only 10 seconds for our answer, so we give up earlier.
CONNECT_TIMEOUT_SECONDS = 4
STATEMENT_TIMEOUT_MS = 4000

# After a crash, a job can be tried once more. Each try has its own cost limit, so one build
# can cost at most two times max_cost_usd in config/agent.toml.
MAX_TRIES = 2
# A job that runs longer than this was left behind by a worker that is gone.
ABANDONED_AFTER_MINUTES = 30

# UNIQUE makes the database itself refuse a second job for the same build, also when two
# messages arrive at the same moment. A build that a person starts again has a new attempt.
CREATE_JOBS = """
CREATE TABLE IF NOT EXISTS jobs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    repository text NOT NULL,
    run_id bigint NOT NULL,
    run_attempt integer NOT NULL,
    status text NOT NULL DEFAULT 'waiting',
    tries integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    run_after timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    report text,
    error text,
    CHECK (status IN ('waiting', 'running', 'done', 'failed')),
    UNIQUE (repository, run_id, run_attempt)
)
"""

STATUSES = ("waiting", "running", "done", "failed")

# Since when we look after a repository
CREATE_WATCHED = """
CREATE TABLE IF NOT EXISTS watched (
    repository text PRIMARY KEY,
    since timestamptz NOT NULL DEFAULT now()
)
"""

# What each try has used. The price can change later, so the cost is saved and not calculated again.
CREATE_TRIES = """
CREATE TABLE IF NOT EXISTS tries (
    job_id bigint NOT NULL REFERENCES jobs (id),
    try_number integer NOT NULL,
    finished_at timestamptz NOT NULL DEFAULT now(),
    outcome text NOT NULL,
    model text NOT NULL,
    model_calls integer NOT NULL,
    input_tokens bigint NOT NULL,
    output_tokens bigint NOT NULL,
    cost_usd numeric NOT NULL,
    seconds double precision NOT NULL,
    PRIMARY KEY (job_id, try_number)
)
"""

# The values travel separately from the SQL text, so they can never become a command.
ADD_JOB = """
INSERT INTO jobs (repository, run_id, run_attempt)
VALUES (%s, %s, %s)
ON CONFLICT (repository, run_id, run_attempt) DO NOTHING
"""


# A job that a worker left behind after its last try
CLOSE_ABANDONED = """
UPDATE jobs
SET status = 'failed', finished_at = now(), error = 'The worker stopped during this job.'
WHERE status = 'running' AND tries >= %(max_tries)s
    AND started_at < now() - make_interval(mins => %(minutes)s)
"""

# FOR UPDATE locks the row, and SKIP LOCKED jumps over rows that another worker has locked.
# So two workers can never take the same job.
TAKE_JOB = """
UPDATE jobs
SET status = 'running', tries = tries + 1, started_at = now()
WHERE id = (
    SELECT id FROM jobs
    WHERE (status = 'waiting' AND run_after <= now())
        OR (status = 'running' AND started_at < now() - make_interval(mins => %(minutes)s))
    ORDER BY id
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING id, repository, run_id, tries
"""

# "tries" makes sure that a very slow worker cannot change a job that another one has now.
FINISH_JOB = """
UPDATE jobs SET status = 'done', finished_at = now(), report = %(report)s, error = NULL
WHERE id = %(id)s AND status = 'running' AND tries = %(tries)s
"""

RETRY_JOB = """
UPDATE jobs
SET status = 'waiting', run_after = now() + make_interval(secs => %(seconds)s), error = %(error)s
WHERE id = %(id)s AND status = 'running' AND tries = %(tries)s
"""

FAIL_JOB = """
UPDATE jobs SET status = 'failed', finished_at = now(), error = %(error)s
WHERE id = %(id)s AND status = 'running' AND tries = %(tries)s
"""

# Saved also if the job belongs to another worker by now: the money is spent anyway.
ADD_TRY = """
INSERT INTO tries (job_id, try_number, outcome, model, model_calls, input_tokens, output_tokens,
    cost_usd, seconds)
VALUES (%(job_id)s, %(try_number)s, %(outcome)s, %(model)s, %(model_calls)s, %(input_tokens)s,
    %(output_tokens)s, %(cost_usd)s, %(seconds)s)
ON CONFLICT (job_id, try_number) DO NOTHING
"""

ADD_UP_TRIES = """
SELECT count(*) AS tries,
    coalesce(sum(model_calls), 0)::bigint AS model_calls,
    coalesce(sum(input_tokens + output_tokens), 0)::bigint AS tokens,
    coalesce(sum(cost_usd), 0) AS cost_usd
FROM tries
WHERE %(since)s::timestamptz IS NULL OR finished_at >= %(since)s
"""

COUNT_JOBS = "SELECT status, count(*) FROM jobs GROUP BY status"

LAST_TRIES = """
SELECT job_id, try_number, finished_at, outcome, cost_usd, seconds
FROM tries
ORDER BY finished_at DESC, job_id DESC
LIMIT %s
"""


@dataclass(frozen=True)
class TakenJob:
    """A job that belongs to this worker now."""

    id: int
    repository: str
    run_id: int
    tries: int


@dataclass(frozen=True)
class Total:
    """What several tries have used together."""

    tries: int
    model_calls: int
    tokens: int
    cost_usd: Decimal


@dataclass(frozen=True)
class SavedTry:
    job_id: int
    try_number: int
    finished_at: datetime
    outcome: str
    cost_usd: Decimal
    seconds: float


class JobQueue:
    def __init__(self, database_url: str, password: str) -> None:
        self._database_url = database_url
        self._password = password

    def prepare(self) -> None:
        """Create the tables if they are not there yet."""
        with self._connect() as connection:
            connection.execute(CREATE_JOBS)
            connection.execute(CREATE_WATCHED)
            connection.execute(CREATE_TRIES)

    def add(self, job: Job) -> bool:
        """Save the job. False means that this build already has one."""
        with self._connect() as connection:
            cursor = connection.execute(ADD_JOB, (job.repository, job.run_id, job.run_attempt))
            return cursor.rowcount == 1

    def watch(self, repository: str) -> datetime:
        """Since when we look after this repository. The first call starts it."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO watched (repository) VALUES (%s) ON CONFLICT DO NOTHING", (repository,)
            )
            row = connection.execute(
                "SELECT since FROM watched WHERE repository = %s", (repository,)
            ).fetchone()
            assert row is not None  # noqa: S101 - the line above has saved it
            since: datetime = row[0]
            return since

    def take(self) -> TakenJob | None:
        """Take the oldest job that waits, or None if there is none."""
        values = {"max_tries": MAX_TRIES, "minutes": ABANDONED_AFTER_MINUTES}
        with self._connect() as connection:
            connection.execute(CLOSE_ABANDONED, values)
            with connection.cursor(row_factory=class_row(TakenJob)) as cursor:
                return cursor.execute(TAKE_JOB, values).fetchone()

    def finish(self, job: TakenJob, report: str, spent: Spent) -> None:
        with self._connect() as connection:
            self._add_try(connection, job, spent)
            connection.execute(FINISH_JOB, {"id": job.id, "tries": job.tries, "report": report})

    def fail(
        self, job: TakenJob, error: str, retry_after_seconds: int | None, spent: Spent
    ) -> None:
        """Save the error. The job waits for another try, except after the last one."""
        values = {"id": job.id, "tries": job.tries, "error": error, "seconds": retry_after_seconds}
        may_retry = retry_after_seconds is not None and job.tries < MAX_TRIES
        with self._connect() as connection:
            self._add_try(connection, job, spent)
            connection.execute(RETRY_JOB if may_retry else FAIL_JOB, values)

    def count(self) -> dict[str, int]:
        """How many jobs have which status."""
        with self._connect() as connection:
            rows = connection.execute(COUNT_JOBS).fetchall()
        # A status without a job has no row, but it is still a number: zero.
        return dict.fromkeys(STATUSES, 0) | {status: count for status, count in rows}

    def total(self, since: datetime | None) -> Total:
        """What all tries since this moment have used. None means since the first one."""
        with self._connect() as connection:
            with connection.cursor(row_factory=class_row(Total)) as cursor:
                total = cursor.execute(ADD_UP_TRIES, {"since": since}).fetchone()
                assert total is not None  # noqa: S101 - a sum always has one row
                return total

    def last_tries(self, limit: int) -> list[SavedTry]:
        """The newest tries first."""
        with self._connect() as connection:
            with connection.cursor(row_factory=class_row(SavedTry)) as cursor:
                return cursor.execute(LAST_TRIES, (limit,)).fetchall()

    @staticmethod
    def _add_try(
        connection: psycopg.Connection[tuple[Any, ...]], job: TakenJob, spent: Spent
    ) -> None:
        connection.execute(ADD_TRY, {"job_id": job.id, "try_number": job.tries, **asdict(spent)})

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
