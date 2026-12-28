"""Decides which files the agent may never change."""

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
    raise NotImplementedError("Rajeev writes this function in stage 3")
