"""Reads config/agent.toml: the model, its price and the limits for one build."""

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from build_fixer.agent.errors import ConfigError

DEFAULT_CONFIG_PATH = Path("config/agent.toml")

# Money is a Decimal, because a float cannot hold 0.1 exactly.
Dollars = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class _Section(BaseModel):
    # extra="forbid" finds spelling mistakes: a limit with a wrong name must not be ignored.
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelConfig(_Section):
    provider: Literal["groq", "bedrock"]
    name: str = Field(min_length=1)
    max_output_tokens: int = Field(gt=0)
    timeout_seconds: int = Field(gt=0)
    max_retries: int = Field(ge=0, le=5)


class Price(_Section):
    input_per_million_usd: Dollars
    output_per_million_usd: Dollars


class Limits(_Section):
    max_model_calls: int = Field(gt=0)
    max_cost_usd: Dollars = Field(gt=0)


class Reading(_Section):
    max_log_characters: int = Field(gt=0)
    max_changes_characters: int = Field(gt=0)
    max_lookup_characters: int = Field(gt=0)


class AgentConfig(_Section):
    model: ModelConfig
    price: Price
    limits: Limits
    reading: Reading


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AgentConfig:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigError(f"Cannot read {path}. Run the command in the project folder.") from error
    try:
        return AgentConfig.model_validate(tomllib.loads(text, parse_float=Decimal))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not a correct TOML file: {error}") from error
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
            for problem in error.errors()
        )
        raise ConfigError(f"{path} has a wrong setting. {problems}") from error
