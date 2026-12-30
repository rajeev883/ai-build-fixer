"""One line in a file for each finished build. It holds what the agent did, and no score.

So a mistake in the scoring can be corrected later without asking the AI model again.
"""

import hashlib
import re
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from build_fixer import agent
from build_fixer.agent.config import DEFAULT_CONFIG_PATH
from build_fixer.agent.explanation import Kind
from build_fixer.agent.graph import Report
from build_fixer.evaluation.errors import EvaluationError


class BuildResult(BaseModel):
    """What the agent did with one build."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    build_id: int
    model: str
    agent_version: str
    seconds: float
    # Both are empty if the agent stopped at one of its limits.
    model_calls: int | None = None
    cost_usd: Decimal | None = None

    # The answer of the agent. "is_sure" is false if it named no cause or was not sure.
    is_sure: bool = False
    kind: Kind | None = None
    file: str | None = None
    cause: str = ""
    log_lines: list[str] = []
    # Why the agent could not prove its answer
    problems: list[str] = []
    # How often the agent stopped on this build because Groq could not read the model's answer.
    # The time, calls and cost above are only those of the last try.
    stopped_tries: int = 0

    # The change that the agent suggests. Empty if it suggests none.
    diff: str = ""
    no_fix_reasons: list[str] = []
    tests_before: str = ""
    tests_after: str = ""
    not_tested_reason: str = ""

    @property
    def has_fix(self) -> bool:
        """True if the agent suggests a change."""
        return self.diff != ""

    @property
    def is_proven(self) -> bool:
        """True if the tests failed without the change and pass with it."""
        return self.has_fix and not self.not_tested_reason


def to_result(
    build_id: int, report: Report, *, model: str, agent_version: str, seconds: float
) -> BuildResult:
    explanation = report.explanation
    return BuildResult(
        build_id=build_id,
        model=model,
        agent_version=agent_version,
        seconds=round(seconds, 1),
        model_calls=report.usage.model_calls,
        cost_usd=report.usage.cost_usd,
        is_sure=explanation is not None and explanation.is_sure,
        kind=explanation.kind if explanation else None,
        file=explanation.file if explanation else None,
        cause=explanation.cause if explanation else "",
        log_lines=report.log_lines,
        problems=report.problems,
        diff=report.diff,
        no_fix_reasons=report.no_fix_reasons,
        tests_before=report.tests_before,
        tests_after=report.tests_after,
        not_tested_reason=report.not_tested_reason,
    )


def agent_version(config_path: Path = DEFAULT_CONFIG_PATH) -> str:
    """Changes with every change in the agent, its tools or its settings, such as a new prompt."""
    package = Path(agent.__path__[0]).parent
    code = [
        path
        for part in ("agent", "mcp_server", "sandbox")
        for path in sorted((package / part).glob("*"))
        if path.is_file()
    ]
    digest = hashlib.sha256()
    for path in [*code, config_path, config_path.with_name("sandbox.toml")]:
        # Read as text, so the line ends of Windows do not count as a change.
        digest.update(path.read_text(encoding="utf-8").encode())
    return digest.hexdigest()[:12]


class ResultFile:
    """The results of one round."""

    def __init__(self, folder: Path, round_name: str) -> None:
        # The name becomes a file name, so it must not lead out of the folder.
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", round_name):
            raise EvaluationError("Use only small letters, numbers and - for the round.")
        self.path = folder / f"{round_name}.jsonl"

    def load(self) -> list[BuildResult]:
        if not self.path.exists():
            return []
        try:
            return [
                BuildResult.model_validate_json(line)
                for line in self.path.read_text(encoding="utf-8").splitlines()
            ]
        except ValidationError as error:
            raise EvaluationError(f"{self.path} has a line that cannot be read.") from error

    def add(self, result: BuildResult) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(result.model_dump_json() + "\n")
