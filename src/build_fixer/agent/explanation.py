"""The form the model fills in, and the check that its proof is real."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

# Shorter pieces, such as "1" or "error", are in almost every log and prove nothing.
MIN_QUOTE_CHARACTERS = 8


class Kind(StrEnum):
    """What kind of problem broke the build. The evaluation in stage 5 uses the same kinds."""

    FAILED_TEST = "failed_test"
    WRONG_IMPORT = "wrong_import"
    DEPENDENCY = "dependency"
    LINT_OR_TYPE = "lint_or_type"
    DOCKERFILE = "dockerfile"
    CONFIGURATION = "configuration"
    FLAKY_TEST = "flaky_test"
    OTHER = "other"


class Explanation(BaseModel):
    """Why the build failed."""

    # No default values here: Groq's strict mode wants every field to be filled in.
    model_config = ConfigDict(extra="forbid")

    is_sure: bool = Field(description="False if the log and the code do not prove one cause.")
    kind: Kind
    cause: str = Field(
        description="The cause in two or three simple sentences. If not sure, what is missing."
    )
    file: str | None = Field(description="Path of the file with the mistake, or null.")
    log_lines: list[str] = Field(
        description="One to three lines, copied exactly from the log, that prove the cause."
    )


def find_line(quote: str, log: str) -> str | None:
    """Return the line of the log that contains the quote. Spaces do not matter."""
    wanted = " ".join(quote.split())
    if len(wanted) < MIN_QUOTE_CHARACTERS:
        return None
    for line in log.split("\n"):
        if wanted in " ".join(line.split()):
            return line.strip()
    return None


def find_problems(explanation: Explanation, *, log: str, seen: str) -> list[str]:
    """Check the proof with normal code. An empty list means that everything is real.

    This proves that the lines and the file exist. It cannot prove that the cause is right.
    """
    problems = [
        f"This line is not in the log, or it is too short: {quote!r}"
        for quote in explanation.log_lines
        if find_line(quote, log) is None
    ]
    if not explanation.log_lines:
        problems.append("There is no line from the log.")
    if explanation.file is not None and (
        not explanation.file.strip() or explanation.file not in seen
    ):
        problems.append(f"This file was never seen: {explanation.file!r}")
    return problems
