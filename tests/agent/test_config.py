from decimal import Decimal
from pathlib import Path

import pytest

from build_fixer.agent.config import load_config
from build_fixer.agent.errors import ConfigError

REAL_CONFIG = Path(__file__).parents[2] / "config" / "agent.toml"


def changed_config(folder: Path, old: str, new: str) -> Path:
    text = REAL_CONFIG.read_text(encoding="utf-8")
    assert old in text
    path = folder / "agent.toml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path


def test_the_real_config_file_is_correct() -> None:
    config = load_config(REAL_CONFIG)

    assert config.model.provider == "groq"
    assert config.price.input_per_million_usd == Decimal("0.33")


@pytest.mark.parametrize(
    ("old", "new", "setting"),
    [
        ('provider = "groq"', 'provider = "other"', "model.provider"),
        ("max_model_calls = 10", "max_model_calls = 0", "limits.max_model_calls"),
        ("max_model_calls = 10", "", "limits.max_model_calls"),
        ("max_model_calls = 10", "max_modell_calls = 10", "limits.max_modell_calls"),
        ("max_cost_usd = 0.03", "max_cost_usd = 0", "limits.max_cost_usd"),
        ("max_cost_usd = 0.03", "max_cost_usd = nan", "limits.max_cost_usd"),
        ("max_cost_usd = 0.03", "max_cost_usd = inf", "limits.max_cost_usd"),
        ("= 0.33", "= -1", "price.input_per_million_usd"),
    ],
)
def test_names_a_wrong_or_missing_setting(tmp_path: Path, old: str, new: str, setting: str) -> None:
    with pytest.raises(ConfigError, match=setting):
        load_config(changed_config(tmp_path, old, new))


def test_explains_a_broken_or_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not a correct TOML file"):
        load_config(changed_config(tmp_path, "[limits]", "[limits"))
    with pytest.raises(ConfigError, match="Cannot read"):
        load_config(tmp_path / "missing.toml")
