"""Errors that a tool expects. Their messages are shown to the AI model.

The MCP SDK hides the text of every other exception, so a crash cannot leak details.
"""

from mcp.server.mcpserver.exceptions import ToolError


class RefusedError(ToolError):
    """A safety rule forbids this call. The audit log marks it as "refused"."""


class RepositoryNotAllowedError(RefusedError):
    """The repository is not in the allowed list."""


class SecretFileError(RefusedError):
    """The file usually holds secrets."""


class UnsafePathError(RefusedError):
    """The path could lead out of the repository."""


class NotProvenError(RefusedError):
    """The sandbox has not shown that this exact change works."""


class PullRequestRefusedError(RefusedError):
    """A safety rule forbids a pull request for this build or this file."""


class GitHubError(ToolError):
    """GitHub refused the request, could not be reached, or sent an answer we cannot use."""


class GitHubUnavailableError(GitHubError):
    """GitHub does not work for us right now. This says nothing about what we asked for."""


class SandboxFailedError(ToolError):
    """The sandbox could not do its work, for example because Docker is not running."""


class ToolTimeoutError(ToolError):
    """The tool took too long and was stopped."""
