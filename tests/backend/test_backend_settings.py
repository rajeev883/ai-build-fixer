import pytest

from build_fixer.backend.settings import DEFAULT_DATABASE_URL, load_backend_settings, load_host
from build_fixer.mcp_server.settings import SettingsError

ENVIRONMENT = {
    "ALLOWED_REPOSITORIES": "octo/shop",
    "GITHUB_WEBHOOK_SECRET": "s" * 32,
    "DATABASE_PASSWORD": "test-password",
    "DATABASE_URL": "",
}


def test_reads_all_settings() -> None:
    settings = load_backend_settings(ENVIRONMENT)

    assert settings.allowed_repositories == ("octo/shop",)
    assert settings.webhook_secret == "s" * 32
    assert settings.database.password == "test-password"  # noqa: S105
    assert settings.database.url == DEFAULT_DATABASE_URL


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("GITHUB_WEBHOOK_SECRET", ""),
        ("GITHUB_WEBHOOK_SECRET", "short"),
        ("DATABASE_PASSWORD", ""),
        ("ALLOWED_REPOSITORIES", ""),
    ],
)
def test_refuses_missing_or_weak_settings(name: str, value: str) -> None:
    with pytest.raises(SettingsError, match=name):
        load_backend_settings(ENVIRONMENT | {name: value})


def test_printing_the_settings_does_not_show_the_secrets() -> None:
    shown = repr(load_backend_settings(ENVIRONMENT))

    assert "s" * 32 not in shown
    assert "test-password" not in shown


@pytest.mark.parametrize("environment", [{}, {"BACKEND_HOST": ""}])
def test_only_this_computer_reaches_the_backend_by_default(environment: dict[str, str]) -> None:
    assert load_host(environment) == "127.0.0.1"
