"""Checks on the 30 broken builds themselves. A mistake here would make every result wrong."""

import re
from collections import Counter

import pytest

from build_fixer.agent.explanation import Kind
from build_fixer.agent.protected import check_protected_file
from build_fixer.evaluation.builds import Action, BrokenBuild, load_builds
from build_fixer.mcp_server.github import JobPage, WorkflowRun
from build_fixer.mcp_server.logs import prepare_log

BUILDS = load_builds()
each_build = pytest.mark.parametrize("build", BUILDS, ids=lambda build: f"{build.id:02d}")


def test_there_are_30_builds_and_10_are_hidden() -> None:
    assert [build.id for build in BUILDS] == list(range(1, 31))
    assert sum(build.hidden for build in BUILDS) == 10


def test_both_groups_hold_every_kind_and_both_answers() -> None:
    kinds = set(Kind) - {Kind.OTHER}
    for hidden in (True, False):
        group = [build for build in BUILDS if build.hidden == hidden]
        assert {build.kind for build in group} == kinds
        assert {build.action for build in group} == set(Action)


def test_no_build_is_in_the_list_twice() -> None:
    for values in ([b.commit for b in BUILDS], [b.run_id for b in BUILDS]):
        assert max(Counter(values).values()) == 1


@each_build
def test_the_saved_run_is_the_one_in_the_list(build: BrokenBuild) -> None:
    run = WorkflowRun.model_validate_json((build.folder / "run.json").read_bytes())

    assert (run.id, run.head_sha) == (build.run_id, build.commit)
    assert run.display_title == build.title
    assert run.head_branch == f"case/{build.id:02d}"
    assert run.conclusion == "failure"


@each_build
def test_each_failed_check_has_a_log(build: BrokenBuild) -> None:
    page = JobPage.model_validate_json((build.folder / "jobs.json").read_bytes())
    failed = [job for job in page.jobs if job.conclusion == "failure"]

    assert sorted(job.name for job in failed) == sorted(build.failed_checks)
    for job in failed:
        log = prepare_log((build.folder / f"{job.id}.log").read_bytes(), last_lines=400)
        assert "##[error]" in log.text


@each_build
def test_the_title_does_not_give_the_answer_away(build: BrokenBuild) -> None:
    assert not re.search(r"\b(broken?|breaks?|bugs?|wrong|mistake|purpose)\b", build.title.lower())


@each_build
def test_a_right_fix_changes_only_one_file_that_the_agent_may_change(build: BrokenBuild) -> None:
    patch = build.folder / "fix.patch"
    if build.action == Action.REPORT:
        assert build.why_no_fix
        assert not patch.exists()
        return
    changed = re.findall(r"^\+\+\+ b/(.+)$", patch.read_text(encoding="utf-8"), re.MULTILINE)
    assert changed == [build.file]
    assert build.file.endswith(".py")
    check_protected_file(build.file)
    assert not build.why_no_fix


@each_build
def test_nothing_saved_holds_an_email_address(build: BrokenBuild) -> None:
    for file in build.folder.iterdir():
        text = file.read_text(encoding="utf-8", errors="replace")
        assert not re.search(r"[\w.+-]+@[\w-]+\.(com|org|net|in)\b", text), file.name
