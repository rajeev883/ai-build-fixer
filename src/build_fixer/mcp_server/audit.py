"""Audit log: one line of JSON for every tool call, including refused and failed calls."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

Outcome = Literal["ok", "refused", "error", "timeout", "crash", "cancelled"]

# The model chooses the arguments, so a very long one must not fill the disk.
MAX_ARGUMENTS_LENGTH = 1000


class AuditLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        # Open the file once now, so a wrong path stops the server at the start.
        with path.open("a", encoding="utf-8"):
            pass

    def record(
        self,
        *,
        tool: str,
        arguments: dict[str, Any],
        outcome: Outcome,
        duration_ms: int,
        error: str | None = None,
    ) -> None:
        arguments_text = json.dumps(arguments, default=str)
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "tool": tool[:100],
            "arguments": arguments
            if len(arguments_text) <= MAX_ARGUMENTS_LENGTH
            else arguments_text[:MAX_ARGUMENTS_LENGTH] + "... (cut)",
            "outcome": outcome,
            "duration_ms": duration_ms,
            "error": error,
        }
        # json.dumps writes a line break inside a value as \n, so nobody can fake an extra entry.
        with self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, default=str) + "\n")
