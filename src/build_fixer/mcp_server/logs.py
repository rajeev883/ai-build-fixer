"""Prepares a build log for the AI model: clean it, remove the secrets, keep the end."""

import re
from dataclasses import dataclass

from build_fixer.mcp_server.redact import remove_secrets

# A few very long lines must not fill the model's memory.
MAX_LOG_CHARACTERS = 60_000

_COLOR_CODE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# GitHub starts each line with a time such as "2026-12-28T05:45:13.6392012Z ".
_TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z ?", re.MULTILINE)


@dataclass(frozen=True)
class PreparedLog:
    text: str
    total_lines: int
    is_cut: bool


def prepare_log(raw: bytes, *, last_lines: int) -> PreparedLog:
    text = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
    # Color codes and times can stand in the middle of a secret and hide it, so they go first.
    text = _TIME.sub("", _COLOR_CODE.sub("", text))
    # Remove the secrets before cutting: half a secret would no longer look like one.
    text = remove_secrets(text)

    lines = text.rstrip("\n").split("\n")
    kept = "\n".join(lines[-last_lines:])
    shown = kept[-MAX_LOG_CHARACTERS:]
    return PreparedLog(
        text=shown,
        total_lines=len(lines),
        is_cut=len(lines) > last_lines or len(kept) > len(shown),
    )
