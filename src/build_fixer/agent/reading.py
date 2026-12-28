"""Turns the answers of the tools into short text for the model.

Short matters: every character costs money, and a free plan allows only a few each minute.
"""

from typing import Any

CUT = "... (cut)"
# One huge file, such as a lock file, must not push out the other changes.
MAX_DIFF_CHARACTERS = 1500


def shorten_end(text: str, length: int) -> str:
    """Keep the start of the text, in whole lines."""
    if len(text) <= length:
        return text
    kept = text[:length].rpartition("\n")[0]
    return f"{kept}\n{CUT}" if kept else CUT


def shorten_start(text: str, length: int) -> str:
    """Keep the end of the text, in whole lines."""
    if len(text) <= length:
        return text
    kept = text[-length:].partition("\n")[2]
    return f"{CUT}\n{kept}" if kept else f"{CUT}\n{text[-length:]}"


def show_logs(logs: dict[str, Any], length: int) -> str:
    """Show the step that failed in each job, or its end if the step is long."""
    jobs = logs["failed_jobs"]
    parts = []
    for job in jobs:
        useful = _failed_step(job["log"])
        steps = ", ".join(job["failed_steps"]) or "unknown"
        parts.append(
            f"Job: {job['name']}. Failed step: {steps}\n"
            + shorten_start(useful, length // len(jobs))
        )
    return "\n\n".join(parts)


def _failed_step(log: str) -> str:
    """Cut a log to the step with the last error. Without an error mark, keep all of it."""
    before, mark, after = log.rpartition("\n##[error]")
    if not mark:
        return log
    # Before this step, GitHub prepared the computer. After the error, it only cleans up.
    _, start, step = before.rpartition("##[group]Run ")
    return start + step + mark + after.partition("\n")[0]


def show_changes(changes: dict[str, Any], length: int) -> str:
    parts = []
    for change in changes["changes"]:
        parts.append(f"Commit {change['commit_sha'][:10]}: {change['message']}")
        for file in change["files"]:
            diff = file["diff"]
            shown = "(not shown)" if diff is None else shorten_end(diff, MAX_DIFF_CHARACTERS)
            parts.append(f"File {file['path']} ({file['status']})\n{shown}")
    return shorten_end("\n".join(parts), length)


def show_lookup(tool: str, answer: dict[str, Any]) -> str:
    if tool == "search_code":
        found = [f"{m['path']}:{m['line_number']}: {m['line']}" for m in answer["matches"]]
        return "\n".join(found) or "No line contains this text."
    first = answer["first_line"]
    lines = answer["text"].split("\n")
    return f"{answer['path'] or 'top folder'}, {answer['total_lines']} lines in all\n" + "\n".join(
        f"{number}: {line}" for number, line in enumerate(lines, start=first)
    )
