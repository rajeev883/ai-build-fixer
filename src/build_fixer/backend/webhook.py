"""Reads a message from GitHub and decides if it needs a job."""

from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from build_fixer.backend.errors import WebhookError
from build_fixer.mcp_server.allowed import AllowedRepositories
from build_fixer.mcp_server.errors import RepositoryNotAllowedError
from build_fixer.mcp_server.github_app import FIX_BRANCH_PREFIX

# The 30 builds of the evaluation are broken on purpose. They must not use up the budget.
EVALUATION_BRANCH_PREFIX = "case/"

# The largest number that fits into the database column.
MAX_ID = 2**63 - 1


class Repository(BaseModel):
    id: int
    full_name: str


class CompletedRun(BaseModel):
    """The fields we use from the "workflow_run" event. GitHub sends many more."""

    id: int = Field(gt=0, le=MAX_ID)
    run_attempt: int = Field(gt=0, le=1_000_000)
    conclusion: str | None
    head_branch: str | None
    # Where the code comes from. It is empty if that repository was deleted.
    head_repository: Repository | None


class WorkflowRunEvent(BaseModel):
    action: str
    repository: Repository
    workflow_run: CompletedRun


@dataclass(frozen=True)
class Job:
    """One failed build that the agent must look at."""

    repository: str
    run_id: int
    run_attempt: int


@dataclass(frozen=True)
class Ignored:
    """The message is fine, but there is nothing to do."""

    reason: str


def read_event(event: str | None, body: bytes, allowed: AllowedRepositories) -> Job | Ignored:
    """Call this only after the signature was checked."""
    # GitHub sends many kinds of events, and a "ping" when a webhook is new.
    if event != "workflow_run":
        return Ignored("not a workflow_run event")
    try:
        message = WorkflowRunEvent.model_validate_json(body)
    except ValidationError as error:
        raise WebhookError("The message is not a workflow_run event in JSON form.") from error

    run = message.workflow_run
    if message.action != "completed" or run.conclusion != "failure":
        return Ignored("not a failed build")
    try:
        repository = allowed.require(message.repository.full_name)
    except RepositoryNotAllowedError:
        return Ignored("repository is not in the allowed list")
    source = run.head_repository
    is_own_code = source is not None and source.id == message.repository.id
    reason = why_no_job(is_own_code, run.head_branch)
    if reason is not None:
        return Ignored(reason)
    return Job(repository=repository, run_id=run.id, run_attempt=run.run_attempt)


def why_no_job(is_own_code: bool, branch: str | None) -> str | None:
    """Why a failed build must not get a job, or None if it should get one."""
    # Anybody can make a copy (a fork) and send a pull request from it. Strangers must not
    # be able to start the agent and use up its budget.
    if not is_own_code:
        return "code comes from another repository"
    # If a fix fails, the agent must not fix its own fix, because that could go on forever.
    if branch is None or branch.startswith(FIX_BRANCH_PREFIX):
        return "no branch, or a branch of the agent itself"
    if branch.startswith(EVALUATION_BRANCH_PREFIX):
        return "broken on purpose for the evaluation"
    return None
