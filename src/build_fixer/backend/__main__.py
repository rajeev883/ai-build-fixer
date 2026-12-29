"""Start the backend: python -m build_fixer.backend"""

import logging
import os
import sys

import anyio
import uvicorn

from build_fixer.backend.app import create_app
from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.metrics import start_metrics
from build_fixer.backend.missed import save_missed_builds
from build_fixer.backend.settings import BackendSettings, load_backend_settings, load_metrics_url
from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.github import GitHubClient
from build_fixer.mcp_server.settings import SettingsError

# Only programs on this computer can reach the server.
HOST = "127.0.0.1"
PORT = 8000


async def look_for_missed_builds(settings: BackendSettings, queue: JobQueue) -> int:
    async with GitHubClient(settings.github_token) as github:
        return await save_missed_builds(github, settings.allowed_repositories, queue)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    # At its normal level this library prints the address of every request.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    try:
        settings = load_backend_settings(os.environ)
        queue = JobQueue(settings.database.url, settings.database.password)
        queue.prepare()
        missed = anyio.run(look_for_missed_builds, settings, queue)
    except (SettingsError, DatabaseError) as error:
        sys.exit(f"Problem: {error}")
    print(f"New jobs for builds that failed while the backend was off: {missed}")
    metrics = start_metrics("backend", load_metrics_url(os.environ))
    metrics.watch_jobs(queue.count)
    app = create_app(
        webhook_secret=settings.webhook_secret,
        allowed=AllowedRepositories(settings.allowed_repositories),
        queue=queue,
        metrics=metrics,
    )
    print(f"The backend waits for messages on http://{HOST}:{PORT}/webhook. Press Ctrl+C to stop.")
    try:
        uvicorn.run(app, host=HOST, port=PORT)
    finally:
        metrics.close()


if __name__ == "__main__":
    main()
