from pathlib import Path

import pytest

from build_fixer.sandbox.config import load_sandbox_config
from build_fixer.sandbox.errors import SandboxConfigError

REAL_CONFIG = Path(__file__).parents[2] / "config" / "sandbox.toml"


def test_the_real_config_file_is_correct() -> None:
    config = load_sandbox_config(REAL_CONFIG)

    assert config.limits.memory_mb == 1024
    assert config.project.test_command[0] == "pytest"


@pytest.mark.parametrize(
    ("old", "new", "setting"),
    [
        # Docker reads 0 as "no limit".
        ("memory_mb = 1024", "memory_mb = 0", "limits.memory_mb"),
        ("cpus = 1.0", "cpus = 0", "limits.cpus"),
        ("max_processes = 256", "max_processes = 0", "limits.max_processes"),
        ("max_processes = 256", "max_processes = -1", "limits.max_processes"),
        ("test_seconds = 120", "test_seconds = 0", "limits.test_seconds"),
        ("test_seconds = 120", "test_secondss = 120", "limits.test_secondss"),
        ('["pytest", "-p", "no:cacheprovider"]', "[]", "project.test_command"),
        ('source_folder = "src"', 'source_folder = "../src"', "project.source_folder"),
        ('source_folder = "src"', 'source_folder = "/etc"', "project.source_folder"),
    ],
)
def test_names_a_wrong_setting(tmp_path: Path, old: str, new: str, setting: str) -> None:
    text = REAL_CONFIG.read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "sandbox.toml"
    path.write_text(text.replace(old, new), encoding="utf-8")

    with pytest.raises(SandboxConfigError, match=setting):
        load_sandbox_config(path)
