"""Decides if a message really comes from GitHub."""


def check_signature(body: bytes, header: str | None, secret: str) -> None:
    """Raise SignatureError if the message is not signed with our secret. Otherwise do nothing.

    body: the message, exactly as it arrived.
    header: the value of X-Hub-Signature-256, or None if it is missing.
    This runs before anything else reads the message.
    The rules are the tests in tests/backend/test_signature.py.
    """
    raise NotImplementedError("Rajeev writes this function in stage 4")
