"""docs/security.md names files and tests as proof. They must exist."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
PAGE = (PROJECT_ROOT / "docs/security.md").read_text(encoding="utf-8")


def test_every_named_file_exists() -> None:
    names = set(re.findall(r"`((?:src|tests|\.github)/[\w./-]+)`", PAGE))

    assert len(names) > 10
    assert [name for name in sorted(names) if not (PROJECT_ROOT / name).exists()] == []


def test_every_named_test_exists() -> None:
    names = set(re.findall(r"`(test_\w+)`", PAGE))
    code = "\n".join(
        path.read_text(encoding="utf-8") for path in (PROJECT_ROOT / "tests").rglob("test_*.py")
    )

    assert len(names) > 15
    assert [name for name in sorted(names) if f"def {name}(" not in code] == []
