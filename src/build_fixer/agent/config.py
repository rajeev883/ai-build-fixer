"""Reads config/agent.toml: the model, its price and the limits for one build."""

from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from build_fixer.agent.errors import ConfigError
from build_fixer.config_file import Section, read_config

DEFAULT_CONFIG_PATH = Path("config/agent.toml")

# Money is a Decimal, because a float cannot hold 0.1 exactly.
Dollars = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class ModelConfig(Section):
    provider: Literal["groq", "bedrock"]
    name: str = Field(min_length=1)
    max_output_tokens: int = Field(gt=0)
    timeout_seconds: int = Field(gt=0)
    max_retries: int = Field(ge=0, le=5)


class Price(Section):
    input_per_million_usd: Dollars
    output_per_million_usd: Dollars


class Limits(Section):
    max_model_calls: int = Field(gt=0)
    max_cost_usd: Dollars = Field(gt=0)


class Reading(Section):
    max_log_characters: int = Field(gt=0)
    max_changes_characters: int = Field(gt=0)
    max_lookup_characters: int = Field(gt=0)


class FixLimits(Section):
    max_changed_lines: int = Field(gt=0)
    max_file_characters: int = Field(gt=0)


class AgentConfig(Section):
    model: ModelConfig
    price: Price
    limits: Limits
    reading: Reading
    fix: FixLimits


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AgentConfig:
    return read_config(path, AgentConfig, ConfigError)
