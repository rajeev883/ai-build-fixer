"""Errors of the evaluation. Their messages are written for the person who runs it."""


class EvaluationError(Exception):
    """The evaluation must stop here. Everything that is finished is already saved."""
