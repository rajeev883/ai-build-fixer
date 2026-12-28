"""Decides if a message really comes from GitHub."""

import hashlib
import hmac

from build_fixer.backend.errors import SignatureError


def check_signature(body: bytes, header: str | None, secret: str) -> None:
    """Raise SignatureError if the message is not signed with our secret. Otherwise do nothing.

    body: the message, exactly as it arrived.
    header: the value of X-Hub-Signature-256, or None if it is missing.
    This runs before anything else reads the message.
    The rules are the tests in tests/backend/test_signature.py.
    """
    if not header:
        raise SignatureError("The signature is missing.")
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    expected = "sha256=" + digest
    # compare_digest takes the same time for every wrong value, so the time gives no hint.
    if not hmac.compare_digest(expected.encode(), header.encode()):
        raise SignatureError("The signature is wrong.")
