import json
from pathlib import Path

import pytest
from kubernetes_secret import NAMES, to_secret

from build_fixer.mcp_server.settings import SettingsError

MANIFESTS = Path(__file__).parents[2] / "infra/kubernetes"
ENVIRONMENT = {
    "ALLOWED_REPOSITORIES": "octo/shop",
    "DATABASE_PASSWORD": "test-password",
    "GITHUB_WEBHOOK_SECRET": "s" * 32,
    "GROQ_API_KEY": "not-for-the-backend",
    "GITHUB_APP_PRIVATE_KEY_PATH": "not-for-the-backend.pem",
}


def test_gives_only_what_the_backend_needs() -> None:
    secret = to_secret(ENVIRONMENT)

    assert set(json.loads(secret)["stringData"]) == set(NAMES)
    assert "not-for-the-backend" not in secret


def test_finds_a_missing_setting_before_the_start() -> None:
    with pytest.raises(SettingsError, match="GITHUB_WEBHOOK_SECRET"):
        to_secret(ENVIRONMENT | {"GITHUB_WEBHOOK_SECRET": ""})


def test_no_secret_is_written_in_the_files() -> None:
    for path in MANIFESTS.glob("*.yaml"):
        assert "kind: Secret" not in path.read_text(encoding="utf-8")


def test_kubernetes_runs_the_same_database_as_compose() -> None:
    def image(path: Path) -> str:
        lines = path.read_text(encoding="utf-8").splitlines()
        return next(line.strip() for line in lines if "image: postgres:" in line)

    assert image(MANIFESTS / "database.yaml") == image(MANIFESTS.parents[1] / "compose.yaml")
