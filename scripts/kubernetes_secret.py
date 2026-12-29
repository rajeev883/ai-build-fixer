"""Gives Kubernetes the settings of the backend from .env:

python -m uv run --env-file .env python scripts/kubernetes_secret.py | kubectl apply -f -

The values go directly to kubectl. They are never in a file or in the list of running programs.
"""

import json
import os
import sys
from collections.abc import Mapping

from build_fixer.backend.settings import load_backend_settings
from build_fixer.mcp_server.settings import SettingsError

# Only what the backend needs. The keys for the AI model and the GitHub App stay outside.
NAMES = ("ALLOWED_REPOSITORIES", "DATABASE_PASSWORD", "GITHUB_TOKEN", "GITHUB_WEBHOOK_SECRET")


def to_secret(environment: Mapping[str, str]) -> str:
    # Find a missing setting now, and not in the log of a container that does not start.
    load_backend_settings({name: environment.get(name, "") for name in NAMES})
    return json.dumps(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "settings", "namespace": "build-fixer"},
            "stringData": {name: environment.get(name, "").strip() for name in NAMES},
        }
    )


def main() -> None:
    if sys.stdout.isatty():
        sys.exit("Problem: this would show your secrets. Add: | kubectl apply -f -")
    try:
        print(to_secret(os.environ))
    except SettingsError as error:
        sys.exit(f"Problem: {error}")


if __name__ == "__main__":
    main()
