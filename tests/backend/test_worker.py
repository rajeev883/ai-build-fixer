"""The worker with a fake queue and a fake agent."""

import anyio
import pytest
from fakes import CONFIG, FakeGroq, say

from build_fixer.agent.errors import LimitReachedError, ModelError
from build_fixer.backend.jobs import JobQueue, TakenJob
from build_fixer.backend.meter import Meter, Outcome, Spent
from build_fixer.backend.metrics import JobClock
from build_fixer.backend.worker import RETRY_AFTER_SECONDS, work_once

pytestmark = pytest.mark.anyio

JOB = TakenJob(id=1, repository="octo/shop", run_id=7, tries=1)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeQueue(JobQueue):
    def __init__(self, *jobs: TakenJob) -> None:
        super().__init__("", "")
        self.waiting = list(jobs)
        self.finished: list[tuple[TakenJob, str]] = []
        self.failed: list[tuple[TakenJob, str, int | None]] = []
        self.spent: list[Spent] = []

    def take(self) -> TakenJob | None:
        return self.waiting.pop(0) if self.waiting else None

    def finish(self, job: TakenJob, report: str, spent: Spent) -> None:
        self.spent.append(spent)
        self.finished.append((job, report))

    def fail(
        self, job: TakenJob, error: str, retry_after_seconds: int | None, spent: Spent
    ) -> None:
        self.spent.append(spent)
        self.failed.append((job, error, retry_after_seconds))


async def test_saves_and_shows_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    queue = FakeQueue(JOB)

    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        return f"The report about run {job.run_id}", Outcome.TESTED_FIX

    assert await work_once(queue, run_job, CONFIG, JobClock()) is True
    assert queue.finished == [(JOB, "The report about run 7")]
    assert queue.failed == []
    assert [spent.outcome for spent in queue.spent] == [Outcome.TESTED_FIX]
    assert "The report about run 7" in capsys.readouterr().out


async def test_says_when_no_job_waits() -> None:
    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        raise AssertionError("There is no job.")

    assert await work_once(FakeQueue(), run_job, CONFIG, JobClock()) is False


@pytest.mark.parametrize(
    ("error", "message", "retry_after"),
    [
        (ModelError("Groq did not answer."), "Groq did not answer.", RETRY_AFTER_SECONDS),
        # The MCP client packs errors into groups.
        (ExceptionGroup("x", [ModelError("Busy.")]), "Busy.", RETRY_AFTER_SECONDS),
        (LimitReachedError("Stopped: too expensive."), "Stopped: too expensive.", None),
        # Codes for the terminal must not get through.
        (ModelError("a\x1b[2J\x00b"), "a[2Jb", RETRY_AFTER_SECONDS),
        (ValueError("private text"), "The agent crashed (ValueError).", RETRY_AFTER_SECONDS),
    ],
)
async def test_an_error_is_saved_and_does_not_stop_the_worker(
    error: Exception, message: str, retry_after: int | None
) -> None:
    queue = FakeQueue(JOB)

    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        raise error

    assert await work_once(queue, run_job, CONFIG, JobClock()) is True
    assert queue.failed == [(JOB, message, retry_after)]
    assert queue.finished == []
    is_limit = isinstance(error, LimitReachedError)
    assert queue.spent[0].outcome == (Outcome.LIMIT if is_limit else Outcome.ERROR)


async def test_stops_a_job_that_takes_too_long() -> None:
    queue = FakeQueue(JOB)

    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        await anyio.sleep_forever()
        raise AssertionError

    await work_once(queue, run_job, CONFIG, JobClock(), timeout_seconds=0.05)

    assert queue.failed == [(JOB, "The agent took too long.", RETRY_AFTER_SECONDS)]


async def test_gives_the_job_back_when_somebody_stops_the_worker() -> None:
    queue = FakeQueue(JOB)

    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        await anyio.sleep_forever()
        raise AssertionError

    with anyio.move_on_after(0.05):
        await work_once(queue, run_job, CONFIG, JobClock())

    assert queue.failed == [(JOB, "The worker was stopped during this job.", 0)]
    assert queue.spent[0].outcome == Outcome.STOPPED


async def test_saves_the_cost_of_a_job_that_failed() -> None:
    queue = FakeQueue(JOB)
    groq = FakeGroq(say("one"), say("two"))

    async def run_job(job: TakenJob, meter: Meter) -> tuple[str, Outcome]:
        model = meter.listen_to(groq.model)
        await model.ainvoke("a question")
        await model.ainvoke("another question")
        raise ModelError("Groq did not answer.")

    await work_once(queue, run_job, CONFIG, JobClock())

    # The fake model says that each answer used 1000 and 100 tokens.
    spent = queue.spent[0]
    assert (spent.model_calls, spent.input_tokens, spent.output_tokens) == (2, 2000, 200)
    assert spent.cost_usd > 0
