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
        useful = _failed_steps(job["log"])
        steps = ", ".join(job["failed_steps"]) or "unknown"
        parts.append(
            f"Job: {job['name']}. Failed step: {steps}\n" + _share(useful, length // len(jobs))
        )
    return "\n\n".join(parts)


def _failed_steps(log: str) -> list[str]:
    """Cut a log to the first step with an error and the steps after it.

    After an error, GitHub runs only steps that should help to find the cause, such as
    "show the log of the app". Without an error mark, keep the whole log.
    """
    first, *others = log.split("\n##[group]Run ")
    steps = [first, *(f"##[group]Run {step}" for step in others)]
    failed = next((number for number, step in enumerate(steps) if "\n##[error]" in step), None)
    if failed is None:
        return [log]
    return [_without_cleanup(step) for step in steps[failed:]]


def _without_cleanup(step: str) -> str:
    before, mark, after = step.rpartition("\n##[error]")
    if mark:
        return before + mark + after.partition("\n")[0]
    return step.partition("\nPost job cleanup.")[0]


def _share(steps: list[str], length: int) -> str:
    """Shorten the steps together. What a short step does not need goes to the longer ones."""
    shown = {}
    left = length
    by_length = sorted(range(len(steps)), key=lambda number: len(steps[number]))
    for done, number in enumerate(by_length):
        shown[number] = shorten_start(steps[number], left // (len(steps) - done))
        left = max(0, left - len(shown[number]))
    return "\n".join(shown[number] for number in range(len(steps)))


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
