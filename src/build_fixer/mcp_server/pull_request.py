"""Writes the text of a pull request.

The cause and the summary come from an AI model, and the lines come from a log. All of them
stand inside code marks. There, GitHub turns nothing into a link, a picture or a message to
a person.
"""

import re
from collections.abc import Sequence

from build_fixer.mcp_server.redact import remove_secrets


def write_body(
    *,
    run_url: str,
    cause: str,
    summary: str,
    log_lines: Sequence[str],
    tests_before: str,
    tests_after: str,
) -> str:
    return f"""The AI Build-Fixer wrote this pull request after [this build failed]({run_url}).

**A person must review it.** The cause can be wrong, and tests do not find every mistake.

## Cause

{_code(cause)}

Lines from the log of the build:

{_block(log_lines)}

## Fix

{_code(summary)}

## Tests in the sandbox

| | Result |
| --- | --- |
| Without the fix | {_code(tests_before)} |
| With the fix | {_code(tests_after)} |
"""


def _code(text: str) -> str:
    """One line of code. A ` would end it, and a | would end a cell of the table."""
    # The log was cleaned before, but the model could still repeat a secret from the code.
    text = remove_secrets(text)
    return "`" + (" ".join(text.replace("`", "'").replace("|", "/").split()) or "-") + "`"


def _block(lines: Sequence[str]) -> str:
    text = remove_secrets("\n".join(lines))
    longest = max((len(marks) for marks in re.findall("`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"
