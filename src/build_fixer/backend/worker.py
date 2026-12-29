"""Takes the waiting jobs, one at a time: python -m build_fixer.backend.worker

It runs the agent for each job, and opens a pull request if the tests have proven the fix.

It is a program of its own. So a slow or broken job never stops the backend from
receiving messages, and each part can be started alone.
"""

import logging
import os
import sys
from collections.abc import Awaitable, Callable

import anyio
import anyio.to_thread
from mcp.shared.exceptions import MCPError

from build_fixer.agent.config import AgentConfig, load_config
from build_fixer.agent.connection import first_error
from build_fixer.agent.errors import AgentError, LimitReachedError
from build_fixer.agent.model import create_model
from build_fixer.agent.report import printable, write_report
from build_fixer.agent.run import run_agent
from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.jobs import JobQueue, TakenJob
from build_fixer.backend.meter import Meter, Outcome, outcome_of
from build_fixer.backend.metrics import JobClock, start_metrics
from build_fixer.backend.settings import load_database_settings, load_metrics_url
from build_fixer.mcp_server.settings import SettingsError, load_settings

# How long to wait before looking for a new job again
PAUSE_SECONDS = 5.0
# One build may take this long. It must be shorter than ABANDONED_AFTER_MINUTES in jobs.py.
JOB_TIMEOUT_SECONDS = 20 * 60.0
# A busy AI model or a lost internet connection often works again after a while.
RETRY_AFTER_SECONDS = 5 * 60

# Gets a job and a meter that must listen to the model. Returns the report as text and how it ended.
RunJob = Callable[[TakenJob, Meter], Awaitable[tuple[str, Outcome]]]

logger = logging.getLogger(__name__)


async def work(queue: JobQueue, run_job: RunJob, config: AgentConfig, job_clock: JobClock) -> None:
    """Take jobs until somebody stops the program."""
    while True:
        try:
            found_job = await work_once(queue, run_job, config, job_clock)
        except DatabaseError as error:
            # The database may only be restarting.
            logger.error("%s", error)
            found_job = False
        if not found_job:
            await anyio.sleep(PAUSE_SECONDS)


async def work_once(
    queue: JobQueue,
    run_job: RunJob,
    config: AgentConfig,
    job_clock: JobClock,
    *,
    timeout_seconds: float = JOB_TIMEOUT_SECONDS,
) -> bool:
    """Do one job. False means that no job is waiting."""
    job = await anyio.to_thread.run_sync(queue.take)
    if job is None:
        return False
    logger.info("Job %s: run %s of %s, try %s.", job.id, job.run_id, job.repository, job.tries)
    meter = Meter(config)
    try:
        with job_clock.running(), anyio.fail_after(timeout_seconds):
            report, outcome = await run_job(job, meter)
    except Exception as error:
        cause = first_error(error)
        message, retry_after = _explain(cause)
        outcome = Outcome.LIMIT if isinstance(cause, LimitReachedError) else Outcome.ERROR
        logger.error("Job %s failed. %s", job.id, message)
        await anyio.to_thread.run_sync(queue.fail, job, message, retry_after, meter.spent(outcome))
    except BaseException:
        # Somebody pressed Ctrl+C. Give the job back, so the next start can take it at once.
        spent = meter.spent(Outcome.STOPPED)
        queue.fail(job, "The worker was stopped during this job.", 0, spent)
        raise
    else:
        spent = meter.spent(outcome)
        # Show the report first: then it is not lost if the database is down now.
        print(f"\n{report}\n", flush=True)
        await anyio.to_thread.run_sync(queue.finish, job, report, spent)
        logger.info("Job %s is done: %s, $%.4f.", job.id, outcome, spent.cost_usd)
    return True


def _explain(error: BaseException) -> tuple[str, int | None]:
    """What to save, and after how many seconds to try again. None means never."""
    match error:
        case LimitReachedError():
            # Another try would only spend the same money again.
            return printable(str(error)), None
        case AgentError() | MCPError():
            return printable(str(error)), RETRY_AFTER_SECONDS
        case TimeoutError():
            return "The agent took too long.", RETRY_AFTER_SECONDS
        case _:
            # Only the kind of error: the text of a crash could contain anything.
            return f"The agent crashed ({type(error).__name__}).", RETRY_AFTER_SECONDS


def main() -> None:
    # A Windows terminal cannot show every character. Show a "?" and do not stop.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    # At its normal level this library prints the address of every request.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        # Check everything now, and not only when the first job arrives.
        config = load_config()
        model = create_model(config.model, os.environ)
        settings = load_settings(os.environ)
        database = load_database_settings(os.environ)
        queue = JobQueue(database.url, database.password)
        queue.prepare()
    except (AgentError, SettingsError, DatabaseError) as error:
        sys.exit(f"Problem: {error}")

    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        report = await run_agent(
            config,
            meter.listen_to(model),
            os.environ,
            job.repository,
            job.run_id,
            may_open_pull_request=True,
        )
        return write_report(report), outcome_of(report)

    if settings.app_id is None:
        print("The GitHub App is not set up, so the worker only writes reports.")
    print("The worker waits for jobs. Press Ctrl+C to stop.", flush=True)
    metrics = start_metrics("worker", load_metrics_url(os.environ))
    try:
        anyio.run(work, queue, run_job, config, metrics.watch_worker())
    except KeyboardInterrupt:
        sys.exit("Stopped.")
    finally:
        metrics.close()


if __name__ == "__main__":
    main()
