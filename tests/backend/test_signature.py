"""The rules for check_signature(). The numbers in the names are the steps in the guide."""

import hmac

import pytest

from build_fixer.backend.errors import SignatureError
from build_fixer.backend.signature import check_signature

# GitHub's own test values:
# https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries
SECRET = "It's a Secret to Everybody"  # noqa: S105
BODY = b"Hello, World!"
DIGEST = "757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"
HEADER = f"sha256={DIGEST}"


@pytest.mark.parametrize("header", [None, ""])
def test_1_refuses_a_missing_signature(header: str | None) -> None:
    with pytest.raises(SignatureError):
        check_signature(BODY, header, SECRET)


def test_2_accepts_the_example_from_github() -> None:
    check_signature(BODY, HEADER, SECRET)


@pytest.mark.parametrize(
    ("body", "header", "secret"),
    [
        pytest.param(b"Hello, World?", HEADER, SECRET, id="changed message"),
        pytest.param(BODY, HEADER, "another secret", id="another secret"),
        pytest.param(BODY, "sha256=" + "0" * 64, SECRET, id="invented signature"),
        pytest.param(BODY, HEADER[:-1], SECRET, id="signature too short"),
        pytest.param(BODY, DIGEST, SECRET, id="without sha256="),
    ],
)
def test_3_refuses_a_wrong_signature(body: bytes, header: str, secret: str) -> None:
    with pytest.raises(SignatureError):
        check_signature(body, header, secret)


def test_4_uses_the_safe_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    """== stops at the first wrong character, and the time it takes can help an attacker."""
    calls = []
    original = hmac.compare_digest

    def remember(a: bytes, b: bytes) -> bool:
        calls.append((a, b))
        return original(a, b)

    monkeypatch.setattr(hmac, "compare_digest", remember)

    check_signature(BODY, HEADER, SECRET)

    assert len(calls) == 1


def test_5_unusual_characters_are_refused_without_a_crash() -> None:
    with pytest.raises(SignatureError):
        check_signature(BODY, "sha256=é", SECRET)
