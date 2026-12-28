"""Finds failed builds whose message never arrived, for example because the PC was off.

GitHub does not send a failed message again by itself.
"""

import logging
from collections.abc import Iterable

import anyio.to_thread

from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.webhook import Job, why_no_job
from build_fixer.mcp_server.errors import GitHubError
from build_fixer.mcp_server.github import GitHubClient

# How many failed builds to look at in each repository. The newest ones come first.
MAX_RUNS = 30

logger = logging.getLogger(__name__)


async def save_missed_builds(
    github: GitHubClient, repositories: Iterable[str], queue: JobQueue
) -> int:
    """Save a job for every missed build and return how many are new.

    Builds from before the first start of the backend are old news, so they get no job.
    """
    saved = 0
    for repository in repositories:
        watched_since = await anyio.to_thread.run_sync(queue.watch, repository)
        try:
            page = await github.list_failed_runs(repository, branch=None, limit=MAX_RUNS)
        except GitHubError as error:
            # New messages can still arrive, so this must not stop the backend.
            logger.warning("Could not look for missed builds of %s. %s", repository, error)
            continue
        for run in page.workflow_runs:
            source = run.head_repository
            is_own_code = source is not None and source.full_name.lower() == repository.lower()
            if run.created_at < watched_since or why_no_job(is_own_code, run.head_branch):
                continue
            job = Job(repository=repository, run_id=run.id, run_attempt=run.run_attempt)
            if await anyio.to_thread.run_sync(queue.add, job):
                saved += 1
    return saved
