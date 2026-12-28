"""Fixtures for the MCP server tests."""

from pathlib import Path

import pytest
from harness import Harness


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path / "logs" / "audit.jsonl")
