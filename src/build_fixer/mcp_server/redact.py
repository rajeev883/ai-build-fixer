"""Removes secrets from text before the AI model can read it."""

import re

REMOVED = "[REMOVED]"


def remove_secrets(text: str) -> str:
    """Return the text with every secret replaced by [REMOVED].

    The kinds of secrets to find are the tests in tests/mcp_server/test_redact.py.
    Everything else must stay the same, because the agent needs it to find the cause.
    """
    # 1. GitHub tokens
    text = re.sub(r"(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_.-]+", REMOVED, text)

    # 2. AWS key IDs
    text = re.sub(r"AKIA[A-Z0-9]{16}", REMOVED, text)

    # 3. Bearer values: keep the word "Bearer "
    text = re.sub(r"(Bearer )\S+", r"\1[REMOVED]", text)

    # 4. Passwords in a web address: keep the name and the "@"
    text = re.sub(r"(://[^:/@\s]+:)[^:/@\s]+@", r"\1[REMOVED]@", text)

    # 5. Values with a telling name: keep the name
    text = re.sub(
        r"((?:password|secret|token|api[_-]key)\s*[=:]\s*)\S+",
        r"\1[REMOVED]",
        text,
        flags=re.IGNORECASE,
    )

    # 6. Private keys, which have many lines
    text = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        REMOVED,
        text,
        flags=re.DOTALL,
    )
    return text