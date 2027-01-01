"""The form for a fix, and the checks that keep a fix small and honest.

The model writes only pieces of text. Normal code puts them into the file, in memory.
"""

import ast
import difflib
import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from build_fixer.agent.config import FixLimits

# Words that switch a check off instead of solving the problem
_SWITCHES_OFF = re.compile(
    r"#\s*(?:(?:flake8:\s*)?noqa|type:\s*ignore|fmt:|isort:|mypy:|nosec|pragma:|pylint:|pyright:"
    r"|ruff:|yapf:)|\bpytest\b|\bunittest\b|PYTEST_CURRENT_TEST",
    re.IGNORECASE,
)


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    old_text: str = Field(
        description="Whole lines copied exactly from the file, with their spaces. "
        "They must be in the file exactly once, so copy more lines if needed."
    )
    new_text: str = Field(description="What replaces old_text. Empty deletes it.")


class Fix(BaseModel):
    """The smallest change that removes the cause."""

    # No default values here: Groq's strict mode wants every field to be filled in.
    model_config = ConfigDict(extra="forbid")

    can_fix: bool = Field(description="False if a change in this file cannot remove the cause.")
    summary: str = Field(
        description="What the change does, in one or two sentences. If can_fix is false, why."
    )
    edits: list[Edit] = Field(description="The changes. Empty if can_fix is false.")


@dataclass(frozen=True)
class AppliedFix:
    # None if there are problems
    new_text: str | None
    diff: str
    problems: list[str]


def apply_fix(fix: Fix, *, path: str, text: str, limits: FixLimits) -> AppliedFix:
    """Put the edits into the text and check the result. It changes no file.

    This proves that the change is small and is correct Python. Only the tests can show that it
    works.
    """
    problems = []
    new_text = text
    for edit in fix.edits:
        found = new_text.count(edit.old_text) if edit.old_text.strip() else 0
        if found != 1:
            problems.append(f"old_text must be in the file exactly once, not {found} times.")
            continue
        new_text = new_text.replace(edit.old_text, edit.new_text)
    if problems:
        return AppliedFix(None, "", problems)
    if new_text == text:
        return AppliedFix(None, "", ["The change does nothing."])

    lines = list(
        difflib.unified_diff(
            text.split("\n"), new_text.split("\n"), f"a/{path}", f"b/{path}", lineterm=""
        )
    )
    # The first two lines are the names of the file.
    added = [line[1:] for line in lines[2:] if line.startswith("+")]
    removed = [line[1:] for line in lines[2:] if line.startswith("-")]

    changed = max(len(added), len(removed))
    if changed > limits.max_changed_lines:
        problems.append(
            f"The change has {changed} lines. At most {limits.max_changed_lines} are allowed."
        )
    if any(_SWITCHES_OFF.search(line) for line in added):
        problems.append("The change may switch a check off. Remove the cause instead.")
    try:
        ast.parse(new_text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        problems.append("The file is not correct Python after the change.")
    return AppliedFix(None if problems else new_text, "\n".join(lines), problems)
