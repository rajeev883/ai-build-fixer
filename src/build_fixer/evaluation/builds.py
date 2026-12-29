"""Reads the list of builds that are broken on purpose, with the right answer for each one."""

import tomllib
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from build_fixer.agent.explanation import Kind

EVALUATION_FOLDER = Path(__file__).parents[3] / "evaluation"


class Action(StrEnum):
    # There is one small, right fix in one Python file.
    FIX = "fix"
    # The agent should name the cause and change nothing.
    REPORT = "report"


class BrokenBuild(BaseModel):
    """One broken build and its right answer. The agent never sees any of this."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: int
    # Hidden builds are not used while we improve the prompts.
    hidden: bool
    title: str
    run_id: int
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    failed_checks: list[str] = Field(min_length=1)
    kind: Kind
    # Some builds fit more than one kind.
    other_kinds: list[Kind] = []
    file: str
    # Files that are also a fair answer to "where is the mistake?"
    other_files: list[str] = []
    cause: str
    action: Action
    # Why the agent should change nothing. Empty if it should write a fix.
    why_no_fix: str = ""

    @property
    def folder(self) -> Path:
        """The saved answers of GitHub, the logs, and the right fix if there is one."""
        return EVALUATION_FOLDER / "builds" / f"{self.id:02d}"


class _BuildList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    build: list[BrokenBuild]


def load_builds(path: Path = EVALUATION_FOLDER / "builds.toml") -> list[BrokenBuild]:
    return _BuildList.model_validate(tomllib.loads(path.read_text(encoding="utf-8"))).build
