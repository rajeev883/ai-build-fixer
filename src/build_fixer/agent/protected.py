"""Decides which files the agent may never change."""

from build_fixer.agent.errors import ProtectedFileError
from build_fixer.mcp_server.code import holds_secrets

# Tests, and everything that GitHub runs
PROTECTED_FOLDERS = {"test", "tests", ".github"}

# Settings that decide what is tested, what is checked, or who must review a change
PROTECTED_NAMES = {
    "conftest.py",
    "pyproject.toml",
    "pytest.toml",
    "pytest.ini",
    "tox.ini",
    "setup.cfg",
    "mypy.ini",
    "ruff.toml",
    ".gitleaks.toml",
    ".pre-commit-config.yaml",
    "codeowners",
}


def check_protected_file(path: str) -> None:
    """Raise ProtectedFileError if the agent must not change this file. Otherwise do nothing.

    This runs before every fix. The rules are the tests in tests/agent/test_protected.py.
    """
    # Upper and lower case must not matter, so "Tests/" is protected too.
    parts = path.lower().split("/")
    folders = parts[:-1]
    name = parts[-1]
    if any(folder in PROTECTED_FOLDERS for folder in folders):
        raise ProtectedFileError(f"{path} is in a protected folder.")
    if name.startswith("test_") or name.endswith("_test.py"):
        raise ProtectedFileError(f"{path} is a test.")
    if name in PROTECTED_NAMES:
        raise ProtectedFileError(f"{path} is a protected settings file.")
    if holds_secrets(path):
        raise ProtectedFileError(f"{path} usually holds secrets.")
