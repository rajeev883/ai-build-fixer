"""Errors of the agent. Their messages are written for the person who runs it."""


class AgentError(Exception):
    """The agent cannot go on. The message says why in simple words."""


class ConfigError(AgentError):
    """The config file or a key is missing or wrong, so the agent must not start."""


class ModelError(AgentError):
    """The AI model refused the request, could not be reached, or sent an unusable answer."""


class LimitReachedError(AgentError):
    """The agent used all the model calls or all the money it may use for one build."""
