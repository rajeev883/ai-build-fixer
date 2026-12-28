"""Settings of the backend, read from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from build_fixer.mcp_server.settings import SettingsError, load_settings

# The database that compose.yaml starts. The password is a setting of its own.
DEFAULT_DATABASE_URL = "postgresql://build_fixer@127.0.0.1:5432/build_fixer"

# A short secret can be guessed, and an empty one would let everybody sign messages.
MIN_SECRET_LENGTH = 32


@dataclass(frozen=True)
class BackendSettings:
    allowed_repositories: tuple[str, ...]
    # repr=False keeps the secrets out of error messages and logs that print the settings.
    webhook_secret: str = field(repr=False)
    database_password: str = field(repr=False)
    # Somebody may write a password into the address, so it is hidden too.
    database_url: str = field(default=DEFAULT_DATABASE_URL, repr=False)


def load_backend_settings(environment: Mapping[str, str]) -> BackendSettings:
    webhook_secret = environment.get("GITHUB_WEBHOOK_SECRET", "").strip()
    if len(webhook_secret) < MIN_SECRET_LENGTH:
        raise SettingsError(
            f"GITHUB_WEBHOOK_SECRET is missing or shorter than {MIN_SECRET_LENGTH} characters."
        )
    database_password = environment.get("DATABASE_PASSWORD", "").strip()
    if not database_password:
        raise SettingsError("DATABASE_PASSWORD is empty.")
    return BackendSettings(
        # The same allowed list as in the MCP server, checked in the same way.
        allowed_repositories=load_settings(environment).allowed_repositories,
        webhook_secret=webhook_secret,
        database_password=database_password,
        database_url=environment.get("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL,
    )
