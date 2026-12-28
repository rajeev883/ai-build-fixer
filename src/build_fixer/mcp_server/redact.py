"""Removes secrets from text before the AI model can read it."""

import re

REMOVED = "[REMOVED]"


def remove_secrets(text: str) -> str:
    """Return the text with every secret replaced by [REMOVED].

    The kinds of secrets to find are the tests in tests/mcp_server/test_redact.py.
    Everything else must stay the same, because the agent needs it to find the cause.
    """
    # 1. GitHub tokens
    text = re.sub(r"(?:gh[oprsu]|github_pat)_[A-Za-z0-9_.-]+", REMOVED, text)

    # 2. AWS key IDs. Temporary ones start with ASIA
    text = re.sub(r"(?:AKIA|ASIA)[A-Z0-9]{16}", REMOVED, text)

    # 3. Bearer values and login headers: keep the words before the value
    text = re.sub(r"(Bearer )\S+", r"\1[REMOVED]", text)
    text = re.sub(
        r"(Authorization: (?:Basic|Token) )\S+", r"\1[REMOVED]", text, flags=re.IGNORECASE
    )

    # 4. Passwords in a web address: keep the name and the "@"
    text = re.sub(r"(://[^:/@\s]*:)[^/@\s]+@", r"\1[REMOVED]@", text)

    # 5. Values with a telling name: keep the name.
    # [ \t] and not \s, because \s also matches a line break and would reach into the next line.
    # The value is "text in quotes", 'text in quotes' or everything up to the next space.
    text = re.sub(
        r"((?:password|secret|token|api[_-]key|secret[_-]access[_-]key)[\"']?[ \t]*[=:][ \t]*)"
        r"(?:\"[^\"\n]*\"|'[^'\n]*'|\S+)",
        r"\1[REMOVED]",
        text,
        flags=re.IGNORECASE,
    )

    # 6. Private keys, which have many lines.
    # (?!-----BEGIN) stops at the next key. Without it, a strange log could take hours.
    text = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?!-----BEGIN).)*?-----END [A-Z ]*PRIVATE KEY-----",
        REMOVED,
        text,
        flags=re.DOTALL,
    )
    return text
