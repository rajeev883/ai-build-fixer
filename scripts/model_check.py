"""Asks the real AI model one short question, to check the key and the connection.

Run it in the project folder:

    python -m uv run --env-file .env python scripts/model_check.py
"""

import os
import sys

import anyio

from build_fixer.agent.budget import Budget
from build_fixer.agent.config import load_config
from build_fixer.agent.errors import AgentError
from build_fixer.agent.model import create_model


async def check() -> None:
    config = load_config()
    print(f"Model: {config.model.name} on {config.model.provider}")
    model = create_model(config.model, os.environ)
    budget = Budget(config.limits, config.price)
    answer = await budget.ask(model, "Reply with one word: ready")
    print(f"Answer: {answer.text}")
    print(f"Counted cost: ${budget.usage.cost_usd:.6f} (the free plan charges nothing)")
    print("The model works.")


def main() -> None:
    try:
        anyio.run(check)
    except AgentError as error:
        sys.exit(f"Problem: {error}")


if __name__ == "__main__":
    main()
