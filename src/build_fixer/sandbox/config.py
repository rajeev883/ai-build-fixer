"""Reads config/sandbox.toml: the limits of the sandbox and the command that it runs."""

from decimal import Decimal
from pathlib import Path
from typing import Annotated

from pydantic import Field

from build_fixer.config_file import Section, read_config
from build_fixer.sandbox.errors import SandboxConfigError

DEFAULT_SANDBOX_CONFIG_PATH = Path("config/sandbox.toml")


class SandboxLimits(Section):
    # Docker reads 0 as "no limit", so every limit must be larger than 0.
    memory_mb: int = Field(ge=64)
    cpus: Decimal = Field(gt=0, allow_inf_nan=False)
    max_processes: int = Field(gt=0)
    temp_mb: int = Field(gt=0)
    install_seconds: int = Field(gt=0)
    test_seconds: int = Field(gt=0)


class Check(Section):
    # Shown to people and to the model, so it must be a simple name.
    name: str = Field(pattern=r"^[A-Za-z][A-Za-z ]{0,29}$")
    command: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)


class ProjectCommands(Section):
    test_command: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    # A folder inside the repository, such as "src" or "backend/src"
    # Lint, types and similar. They run after the tests, each one in a container of its own.
    other_checks: list[Check] = []
    source_folder: str = Field(pattern=r"^(\.|[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*)$")


class SandboxConfig(Section):
    limits: SandboxLimits
    project: ProjectCommands


def load_sandbox_config(path: Path = DEFAULT_SANDBOX_CONFIG_PATH) -> SandboxConfig:
    return read_config(path, SandboxConfig, SandboxConfigError)
