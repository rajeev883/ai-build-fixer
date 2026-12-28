"""Errors of the sandbox. Their messages are written for the person who runs it."""


class SandboxError(Exception):
    """The sandbox could not do its work. This says nothing about the tests."""


class SandboxConfigError(SandboxError):
    """config/sandbox.toml is missing or wrong."""
