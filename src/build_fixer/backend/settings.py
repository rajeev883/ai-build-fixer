"""Settings of the backend, read from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from build_fixer.backend.metrics import DEFAULT_METRICS_URL
from build_fixer.mcp_server.settings import SettingsError, load_settings

# The database that compose.yaml starts. The password is a setting of its own.
DEFAULT_DATABASE_URL = "postgresql://build_fixer@127.0.0.1:5432/build_fixer"

# Only programs on this computer can reach this address.
DEFAULT_HOST = "127.0.0.1"

# A short secret can be guessed, and an empty one would let everybody sign messages.
MIN_SECRET_LENGTH = 32


@dataclass(frozen=True)
class DatabaseSettings:
    # repr=False keeps the secrets out of error messages and logs that print the settings.
    password: str = field(repr=False)
    # Somebody may write a password into the address, so it is hidden too.
    url: str = field(default=DEFAULT_DATABASE_URL, repr=False)


@dataclass(frozen=True)
class BackendSettings:
    allowed_repositories: tuple[str, ...]
    webhook_secret: str = field(repr=False)
    github_token: str | None = field(repr=False)
    database: DatabaseSettings


def load_database_settings(environment: Mapping[str, str]) -> DatabaseSettings:
    password = environment.get("DATABASE_PASSWORD", "").strip()
    if not password:
        raise SettingsError("DATABASE_PASSWORD is empty.")
    return DatabaseSettings(
        password=password,
        url=environment.get("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL,
    )


def load_metrics_url(environment: Mapping[str, str]) -> str:
    return environment.get("METRICS_URL", "").strip() or DEFAULT_METRICS_URL


def load_host(environment: Mapping[str, str]) -> str:
    """Where the backend listens. The Docker image changes it, see Dockerfile."""
    return environment.get("BACKEND_HOST", "").strip() or DEFAULT_HOST


def load_backend_settings(environment: Mapping[str, str]) -> BackendSettings:
    webhook_secret = environment.get("GITHUB_WEBHOOK_SECRET", "").strip()
    if len(webhook_secret) < MIN_SECRET_LENGTH:
        raise SettingsError(
            f"GITHUB_WEBHOOK_SECRET is missing or shorter than {MIN_SECRET_LENGTH} characters."
        )
    # The same allowed list and token as in the MCP server, checked in the same way.
    shared = load_settings(environment)
    return BackendSettings(
        allowed_repositories=shared.allowed_repositories,
        webhook_secret=webhook_secret,
        github_token=shared.github_token,
        database=load_database_settings(environment),
    )
