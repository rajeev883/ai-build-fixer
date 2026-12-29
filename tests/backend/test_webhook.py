from typing import Any

import pytest
from helpers import REPOSITORY, failed_run, to_body

from build_fixer.backend.errors import WebhookError
from build_fixer.backend.webhook import Ignored, Job, read_event
from build_fixer.mcp_server.allowed import AllowedRepositories

ALLOWED = AllowedRepositories([REPOSITORY])


def test_a_failed_build_becomes_a_job() -> None:
    result = read_event("workflow_run", to_body(failed_run()), ALLOWED)

    assert result == Job(repository=REPOSITORY, run_id=52233996492, run_attempt=1)


@pytest.mark.parametrize("event", ["ping", "push", None])
def test_ignores_other_events(event: str | None) -> None:
    assert isinstance(read_event(event, b"{}", ALLOWED), Ignored)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"conclusion": "success"}, "not a failed build"),
        ({"conclusion": "cancelled"}, "not a failed build"),
        ({"conclusion": None}, "not a failed build"),
        ({"head_repository": {"id": 7, "full_name": "stranger/copy"}}, "another repository"),
        ({"head_repository": None}, "another repository"),
        ({"head_branch": "build-fixer/run-1"}, "branch of the agent"),
        ({"head_branch": None}, "no branch"),
        ({"head_branch": "case/07"}, "broken on purpose"),
    ],
)
def test_ignores_runs_that_need_no_job(changes: dict[str, Any], reason: str) -> None:
    result = read_event("workflow_run", to_body(failed_run(**changes)), ALLOWED)

    assert isinstance(result, Ignored)
    assert reason in result.reason


def test_ignores_a_run_that_only_started() -> None:
    message = failed_run() | {"action": "requested"}

    assert isinstance(read_event("workflow_run", to_body(message), ALLOWED), Ignored)


def test_ignores_a_repository_outside_the_allowed_list() -> None:
    result = read_event("workflow_run", to_body(failed_run()), AllowedRepositories(["octo/shop"]))

    assert result == Ignored("repository is not in the allowed list")


@pytest.mark.parametrize(
    "body",
    [b"", b"not json", b"{}", to_body(failed_run(id="x")), to_body(failed_run(id=2**63))],
)
def test_refuses_a_message_in_an_unknown_form(body: bytes) -> None:
    with pytest.raises(WebhookError):
        read_event("workflow_run", body, ALLOWED)
