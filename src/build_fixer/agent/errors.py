"""Errors of the agent. Their messages are written for the person who runs it."""


class AgentError(Exception):
    """The agent cannot go on. The message says why in simple words."""


class ConfigError(AgentError):
    """The config file or a key is missing or wrong, so the agent must not start."""


class ModelError(AgentError):
    """The AI model refused the request, could not be reached, or sent an unusable answer."""


class BadAnswerError(ModelError):
    """The model tried, but its answer does not have the form we asked for."""


class ToolFailedError(AgentError):
    """A tool of the MCP server refused or failed. The message is the server's own."""


class ProtectedFileError(AgentError):
    """A safety rule forbids the agent to change this file."""


class LimitReachedError(AgentError):
    """The agent used all the model calls or all the money it may use for one build."""
