"""Shared by the backend tests."""

import json
from typing import Any

REPOSITORY = "rajeev883/build-fixer-sample-app"


def failed_run(**changes: Any) -> dict[str, Any]:
    """The fields we use from GitHub's message about our build broken on purpose."""
    run = {
        "id": 52233996492,
        "run_attempt": 1,
        "conclusion": "failure",
        "head_branch": "claude/project-thread-ta8opc",
        "head_repository": {"id": 1514670561, "full_name": REPOSITORY},
    }
    return {
        "action": "completed",
        "repository": {"id": 1514670561, "full_name": REPOSITORY},
        "workflow_run": run | changes,
    }


def to_body(message: dict[str, Any]) -> bytes:
    return json.dumps(message).encode()
