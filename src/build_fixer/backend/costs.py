"""Shows what the jobs of the worker have cost: python -m build_fixer.backend.costs"""

import os
import sys
from collections.abc import Sequence
from datetime import datetime, timedelta

from build_fixer.agent.report import printable
from build_fixer.backend.errors import DatabaseError
from build_fixer.backend.jobs import JobQueue, SavedTry, Total
from build_fixer.backend.settings import load_database_settings
from build_fixer.mcp_server.settings import SettingsError

LAST_TRIES = 10


def write_costs(totals: Sequence[tuple[str, Total]], tries: Sequence[SavedTry]) -> str:
    """The tables as text. The times of the tries are shown in the time zone of this computer."""
    if not tries:
        return "No costs are saved yet. The worker saves them for each job it runs."
    lines = ["Period         Tries  Calls   Tokens       Cost"]
    for name, total in totals:
        lines.append(
            f"{name:<13} {total.tries:>6} {total.model_calls:>6} {total.tokens:>8} "
            f"{_dollars(total.cost_usd):>10}"
        )
    lines += ["", "The last tries", "Finished          Job  Try  Seconds       Cost  Result"]
    for one in tries:
        lines.append(
            f"{one.finished_at.astimezone():%Y-%m-%d %H:%M} {one.job_id:>4} {one.try_number:>4} "
            f"{one.seconds:>8.0f} {_dollars(one.cost_usd):>10}  {one.outcome}"
        )
    lines += ["", "The cost is the normal price. The free plan of Groq charges nothing."]
    return printable("\n".join(lines))


def _dollars(cost: object) -> str:
    return f"${cost:.4f}"


def main() -> None:
    try:
        database = load_database_settings(os.environ)
        queue = JobQueue(database.url, database.password)
        queue.prepare()
        # The day starts at midnight on this computer, and not in the time zone of the database.
        today = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        totals = [
            ("Today", queue.total(today)),
            ("Last 7 days", queue.total(today - timedelta(days=6))),
            ("Since start", queue.total(None)),
        ]
        tries = queue.last_tries(LAST_TRIES)
    except (SettingsError, DatabaseError) as error:
        sys.exit(f"Problem: {error}")
    print(write_costs(totals, tries))


if __name__ == "__main__":
    main()
