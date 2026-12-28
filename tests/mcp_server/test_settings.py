from pathlib import Path

import pytest

from build_fixer.mcp_server.settings import SettingsError, load_settings


def test_reads_all_settings() -> None:
    settings = load_settings(
        {
            "ALLOWED_REPOSITORIES": "octo/shop, octo/api ,",
            "GITHUB_TOKEN": "test-value",
            "AUDIT_LOG_PATH": "somewhere/audit.jsonl",
        }
    )

    assert settings.allowed_repositories == ("octo/shop", "octo/api")
    assert settings.github_token == "test-value"  # noqa: S105
    assert settings.audit_log_path == Path("somewhere/audit.jsonl")


def test_empty_optional_settings_use_the_defaults() -> None:
    """A copied .env.example has the names with nothing after the = sign."""
    settings = load_settings(
        {"ALLOWED_REPOSITORIES": "octo/shop", "GITHUB_TOKEN": "", "AUDIT_LOG_PATH": ""}
    )

    assert settings.github_token is None
    assert settings.audit_log_path == Path("logs/audit.jsonl")


@pytest.mark.parametrize("value", ["", " , ", "shop", "octo/shop/extra", "octo/..", "octo/a?b"])
def test_refuses_a_missing_or_wrong_allowed_list(value: str) -> None:
    with pytest.raises(SettingsError, match="ALLOWED_REPOSITORIES"):
        load_settings({"ALLOWED_REPOSITORIES": value})


def test_printing_the_settings_does_not_show_the_token() -> None:
    settings = load_settings({"ALLOWED_REPOSITORIES": "octo/shop", "GITHUB_TOKEN": "test-value"})

    assert "test-value" not in repr(settings)
