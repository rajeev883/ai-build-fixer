"""Removes secrets from text before the AI model can read it."""

REMOVED = "[REMOVED]"


def remove_secrets(text: str) -> str:
    """Return the text with every secret replaced by [REMOVED].

    The kinds of secrets to find are the tests in tests/mcp_server/test_redact.py.
    Everything else must stay the same, because the agent needs it to find the cause.
    """
    raise NotImplementedError("Prakarsh writes this function.")
