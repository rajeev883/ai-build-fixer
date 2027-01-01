"""Removes secrets from text before the AI model can read it."""

import re
from pathlib import PurePosixPath

REMOVED = "[REMOVED]"

# Keys that can be found without a name in front, because each service has its own form.
_KEY_FORMS = re.compile(
    # Groq and GitLab
    r"(?<![\w-])(?:gsk_|glpat-)[\w-]{20,}"
    # Slack
    r"|(?<![\w-])xox[a-z]-[\w-]{10,}"
    # Google
    r"|(?<![\w-])AIza[\w-]{30,}"
    # OpenAI and Anthropic. With a digit, so that a long name with dashes is not a key.
    r"|(?<![\w-])sk-(?=[a-zA-Z_-]{0,60}\d)[\w-]{20,}"
    # Login tokens (JWT): three parts with dots
    r"|(?<![\w-])eyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]*"
)
_PRIVATE_KEY = re.compile(
    # (?!-----BEGIN) stops at the next key. Without it, a strange log could take hours.
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?!-----BEGIN).)*?-----END [A-Z ]*PRIVATE KEY-----",
    re.DOTALL,
)
_NAME = r"(?:password|secret|token|api[_-]key|secret[_-]access[_-]key)"

# In these files, a value without quotes is code, such as token = load_token().
_CODE_ENDINGS = {
    ".c",
    ".cpp",
    ".cs",
    ".go",
    ".h",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".php",
    ".py",
    ".pyi",
    ".rb",
    ".rs",
    ".ts",
    ".tsx",
}
# A text in quotes after a telling name. Between them can be a type: password: str = "..."
# A text with { or $ is filled in later, so it holds no secret itself.
_QUOTED_VALUE = re.compile(
    rf"({_NAME}[\"']?[ \t]*(?::[ \t]*[\w.\[\]| ]{{1,40}})?(?:==?|:)[ \t]*[a-z]{{0,2}})"
    r"(?:\"[^\"\n{$]+\"|'[^'\n{$]+')",
    re.IGNORECASE,
)
# In a settings file, the value can also stand without quotes.
_PLAIN_VALUE = re.compile(
    rf"({_NAME}[ \t]*[=:][ \t]*)(?!(?:true|false|null|none|read|write)\b)[^\s\"'{{}}$<>\[\]()]+"
    r"(?=\s|$)",
    re.IGNORECASE,
)


def remove_secrets(text: str) -> str:
    """Return the text with every secret replaced by [REMOVED].

    The kinds of secrets to find are the tests in tests/mcp_server/test_redact.py.
    Everything else must stay the same, because the agent needs it to find the cause.
    """
    # 1. GitHub tokens
    text = re.sub(r"(?:gh[oprsu]|github_pat)_[A-Za-z0-9_.-]+", REMOVED, text)

    # 1b. Keys of other services
    text = _KEY_FORMS.sub(REMOVED, text)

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
        rf"({_NAME}[\"']?[ \t]*[=:][ \t]*)"
        r"(?:\"[^\"\n]*\"|'[^'\n]*'|\S+)",
        r"\1[REMOVED]",
        text,
        flags=re.IGNORECASE,
    )

    # 6. Private keys, which have many lines.
    return _PRIVATE_KEY.sub(REMOVED, text)


def remove_secrets_from_code(text: str, path: str) -> str:
    """The same for a file or a change of it.

    It is more careful than remove_secrets(): token = load_token() is code and not a secret, and
    the agent must see it. Line breaks stay, so the line numbers stay right.
    """
    text = re.sub(r"(?:gh[oprsu]|github_pat)_[A-Za-z0-9_.-]{20,}", REMOVED, text)
    text = _KEY_FORMS.sub(REMOVED, text)
    text = re.sub(r"(?:AKIA|ASIA)[A-Z0-9]{16}", REMOVED, text)
    text = re.sub(r"(Bearer )[\w.~+/=-]{16,}", r"\1[REMOVED]", text)
    text = re.sub(r"(://[^:/@\s]*:)[^/@\s{$<]+@", r"\1[REMOVED]@", text)
    text = _QUOTED_VALUE.sub(rf'\1"{REMOVED}"', text)
    if PurePosixPath(path.lower()).suffix not in _CODE_ENDINGS:
        text = _PLAIN_VALUE.sub(rf"\1{REMOVED}", text)
    return _PRIVATE_KEY.sub(lambda found: REMOVED + "\n" * found[0].count("\n"), text)
