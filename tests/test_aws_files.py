"""What "terraform test" cannot see in infra/aws. Nothing here needs an AWS account."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
AWS = PROJECT_ROOT / "infra/aws"
SETUP = (AWS / "setup.sh.tftpl").read_text(encoding="utf-8")
CHECKS = (PROJECT_ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")


def test_nobody_can_connect_to_the_server() -> None:
    code = "\n".join(path.read_text(encoding="utf-8") for path in AWS.glob("*.tf"))

    assert "aws_security_group" in code
    assert "ingress" not in code


def test_the_server_gets_the_programs_that_we_test() -> None:
    fingerprints = re.findall(r"(?:KIND|KUBECTL)_SHA256: (\w{64})", CHECKS)

    assert len(fingerprints) == 2
    assert [one for one in fingerprints if one not in SETUP] == []


def test_the_server_replaces_the_settings_of_the_pc() -> None:
    """In a file with settings the first line of a name counts, so the old one must go."""
    demo = (AWS / "demo.sh").read_text(encoding="utf-8")
    removed = re.search(r"/\^\(([A-Z_|]+)\)=/d", demo)
    added = re.findall(r'echo "([A-Z_]+)=', demo)

    assert removed is not None
    assert added and set(added) <= set(removed[1].split("|"))


def test_the_end_is_planned_before_anything_can_fail() -> None:
    assert SETUP.index("enable --now the-end.timer") < SETUP.index("dnf install")
