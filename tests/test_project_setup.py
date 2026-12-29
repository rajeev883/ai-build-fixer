"""Checks on the project itself. Each part gets its own tests when it is built."""

import importlib
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("part", ["mcp_server", "agent", "sandbox", "backend", "evaluation"])
def test_each_part_can_be_imported(part: str) -> None:
    importlib.import_module(f"build_fixer.{part}")


def test_env_example_contains_no_values() -> None:
    """.env.example is public, so a filled-in setting there could be a leaked secret."""
    lines = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    settings = [line for line in lines if line.strip() and not line.startswith("#")]

    # Show only the setting name on failure: the value may be a real secret.
    filled_in = [line.split("=")[0] for line in settings if not line.strip().endswith("=")]

    assert settings, "no settings found in .env.example"
    assert filled_in == []
