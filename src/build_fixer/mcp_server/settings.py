"""Settings of the MCP server, read from environment variables."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_AUDIT_LOG_PATH = Path("logs/audit.jsonl")

# "owner/name", with only the characters GitHub allows. "." and ".." are not names:
# inside a web address they would point to a different place.
_REPOSITORY = re.compile(r"[A-Za-z0-9-]+/(?!\.{1,2}$)[A-Za-z0-9._-]+")


class SettingsError(Exception):
    """A setting is missing or wrong, so the server must not start."""


@dataclass(frozen=True)
class Settings:
    allowed_repositories: tuple[str, ...]
    # repr=False keeps the token out of error messages and logs that print the settings.
    github_token: str | None = field(default=None, repr=False)
    audit_log_path: Path = DEFAULT_AUDIT_LOG_PATH


def load_settings(environment: Mapping[str, str]) -> Settings:
    entries = environment.get("ALLOWED_REPOSITORIES", "").split(",")
    repositories = tuple(entry.strip() for entry in entries if entry.strip())
    if not repositories:
        raise SettingsError("ALLOWED_REPOSITORIES is empty. Example: owner/name,owner/other-name")
    for repository in repositories:
        if not _REPOSITORY.fullmatch(repository):
            raise SettingsError(
                f"ALLOWED_REPOSITORIES has a wrong entry: {repository!r}. Write it as owner/name."
            )

    return Settings(
        allowed_repositories=repositories,
        github_token=environment.get("GITHUB_TOKEN", "").strip() or None,
        audit_log_path=Path(
            environment.get("AUDIT_LOG_PATH", "").strip() or DEFAULT_AUDIT_LOG_PATH
        ),
    )
