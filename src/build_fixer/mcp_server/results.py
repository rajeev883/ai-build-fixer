"""The answers of the tools. The AI model sees the names and descriptions written here."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MAX_JOBS_WITH_LOG = 5


class FailedRun(BaseModel):
    run_id: int
    attempt: int
    workflow: str | None
    title: str
    branch: str | None
    commit_sha: str
    event: str
    created_at: datetime
    url: str


class FailedRuns(BaseModel):
    repository: str
    total_failed: int = Field(description="All matching failed runs, also those not listed here.")
    runs: list[FailedRun]


class JobLog(BaseModel):
    job_id: int
    name: str
    url: str | None
    failed_steps: list[str]
    total_lines: int
    is_cut: bool = Field(description="True if the start of the log is not shown.")
    log: str = Field(description="The end of the log. Secrets are replaced by [REMOVED].")


class RunLogs(BaseModel):
    repository: str
    run_id: int
    total_failed_jobs: int = Field(
        description=f"All failed jobs. Only the first {MAX_JOBS_WITH_LOG} are listed."
    )
    failed_jobs: list[JobLog]


class FileText(BaseModel):
    repository: str
    path: str
    first_line: int = Field(description="Line number of the first line in text.")
    total_lines: int
    is_cut: bool = Field(description="True if the file has more lines after the text.")
    secrets_removed: bool = Field(
        description="True if something in this file looks like a secret. It is [REMOVED]."
    )
    text: str


class SearchMatch(BaseModel):
    path: str
    line_number: int
    line: str


class SearchMatches(BaseModel):
    repository: str
    total_matches: int = Field(description="All matching lines, also those not listed here.")
    matches: list[SearchMatch]
    skipped_files: int = Field(
        description="Files that were not searched: binary, very large, or made to hold secrets."
    )


class ChangedFile(BaseModel):
    path: str
    status: str
    added_lines: int
    removed_lines: int
    diff: str | None = Field(description="Empty for binary files and files that hold secrets.")
    is_cut: bool = Field(description="True if the diff is missing or not complete.")


class Change(BaseModel):
    commit_sha: str
    message: str
    created_at: datetime
    total_files: int
    files: list[ChangedFile]


class RecentChanges(BaseModel):
    repository: str
    changes: list[Change]


class FixPullRequest(BaseModel):
    repository: str
    number: int
    url: str
    is_new: bool = Field(description="False if this build already had a pull request.")


class SandboxTestResult(BaseModel):
    repository: str
    step: Literal["install", "tests"] = Field(
        description="The last step that ran. If install did not pass, no test ran."
    )
    outcome: Literal["passed", "failed", "timeout", "out_of_memory"]
    exit_code: int
    duration_seconds: float = Field(description="Time of the last step.")
    is_cut: bool = Field(description="True if the start of the output is not shown.")
    failed_checks: list[str] = Field(description="Checks that did not pass, such as Tests or Lint.")
    output: str = Field(description="The end of the output. Secrets are replaced by [REMOVED].")
