"""Errors of the backend. Their messages never contain a secret."""


class SignatureError(Exception):
    """The message does not prove that it comes from GitHub."""


class WebhookError(Exception):
    """The message is signed, but it is not in the form that GitHub documents."""


class DatabaseError(Exception):
    """The database did not do what we asked."""
