"""Reads a settings file in TOML form and explains what is wrong with it."""

import tomllib
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError


class Section(BaseModel):
    # extra="forbid" finds spelling mistakes: a limit with a wrong name must not be ignored.
    model_config = ConfigDict(extra="forbid", frozen=True)


def read_config[Model: BaseModel](
    path: Path, model: type[Model], error_type: type[Exception]
) -> Model:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise error_type(f"Cannot read {path}. Run the command in the project folder.") from error
    try:
        return model.model_validate(tomllib.loads(text, parse_float=Decimal))
    except tomllib.TOMLDecodeError as error:
        raise error_type(f"{path} is not a correct TOML file: {error}") from error
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
            for problem in error.errors()
        )
        raise error_type(f"{path} has a wrong setting. {problems}") from error
