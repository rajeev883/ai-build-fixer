"""Connects to the AI model that config/agent.toml names."""

from collections.abc import Mapping

from langchain_core.language_models import BaseChatModel
from langchain_groq import ChatGroq
from pydantic import SecretStr

from build_fixer.agent.config import ModelConfig
from build_fixer.agent.errors import ConfigError


def create_model(config: ModelConfig, environment: Mapping[str, str]) -> BaseChatModel:
    if config.provider == "bedrock":
        return _create_bedrock_model(config, environment)
    return _create_groq_model(config, environment)


def _create_groq_model(config: ModelConfig, environment: Mapping[str, str]) -> BaseChatModel:
    key = environment.get("GROQ_API_KEY", "").strip()
    if not key:
        raise ConfigError("GROQ_API_KEY is empty. Put your Groq key in .env.")
    return ChatGroq(
        model=config.name,
        # SecretStr shows ********** when somebody prints it.
        api_key=SecretStr(key),
        max_tokens=config.max_output_tokens,
        timeout=config.timeout_seconds,
        max_retries=config.max_retries,
        # The same log should give the same explanation, as far as the model allows it.
        temperature=0,
    )


def _create_bedrock_model(config: ModelConfig, environment: Mapping[str, str]) -> BaseChatModel:
    region = environment.get("AWS_REGION", "").strip()
    if not region:
        raise ConfigError("AWS_REGION is empty. Put the region for Amazon Bedrock in .env.")
    try:
        # Imported only here, because the package is large and most people do not need it.
        from botocore.config import Config
        from langchain_aws import ChatBedrockConverse
    except ImportError as error:
        raise ConfigError(
            "Amazon Bedrock needs one more package. Run: python -m uv sync --extra bedrock"
        ) from error
    model: BaseChatModel = ChatBedrockConverse(
        model=config.name,
        region_name=region,
        max_tokens=config.max_output_tokens,
        temperature=0,
        config=Config(
            read_timeout=config.timeout_seconds,
            # botocore counts the first try too.
            retries={"total_max_attempts": config.max_retries + 1},
        ),
    )
    return model
