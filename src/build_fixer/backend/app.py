"""The web server. GitHub sends its messages to /webhook."""

import logging

import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from build_fixer.backend.errors import DatabaseError, SignatureError, WebhookError
from build_fixer.backend.jobs import JobQueue
from build_fixer.backend.metrics import MessageResult, Metrics
from build_fixer.backend.signature import check_signature
from build_fixer.backend.webhook import Ignored, read_event
from build_fixer.mcp_server.allowed import AllowedRepositories

# GitHub never sends more than 25 MB.
MAX_BODY_BYTES = 25_000_000

logger = logging.getLogger(__name__)


def create_app(
    *,
    webhook_secret: str,
    allowed: AllowedRepositories,
    queue: JobQueue,
    metrics: Metrics | None = None,
) -> FastAPI:
    metrics = metrics or Metrics("backend")
    metrics.expect_messages()

    def answer(status: int, result: MessageResult, detail: str) -> JSONResponse:
        # Every message gets exactly one answer, so this is the place to count them.
        metrics.count_message(result)
        return JSONResponse({"result": result, "detail": detail}, status_code=status)

    # The automatic help pages are switched off: only GitHub talks to this server.
    app = FastAPI(title="AI Build-Fixer", openapi_url=None)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhook")
    async def webhook(request: Request) -> JSONResponse:
        body = await _read_limited(request)
        if body is None:
            return answer(413, "refused", "The message is too large.")
        # First the signature. Before that, nothing may trust or even read the message.
        try:
            check_signature(body, request.headers.get("X-Hub-Signature-256"), webhook_secret)
        except SignatureError:
            logger.warning("Refused a message without a correct signature.")
            # The sender does not learn what exactly was wrong.
            return answer(401, "refused", "The signature is missing or wrong.")

        try:
            result = read_event(request.headers.get("X-GitHub-Event"), body, allowed)
        except WebhookError as error:
            return answer(400, "refused", str(error))
        if isinstance(result, Ignored):
            logger.info("Ignored a message: %s.", result.reason)
            return answer(200, "ignored", result.reason)

        try:
            # The database call waits, so it runs in a thread and does not block other messages.
            is_new = await anyio.to_thread.run_sync(queue.add, result)
        except DatabaseError as error:
            logger.error("Could not save the job for run %s. %s", result.run_id, error)
            return answer(503, "failed", "The job could not be saved.")
        if not is_new:
            logger.info("Run %s already has a job.", result.run_id)
            return answer(200, "ignored", "this build already has a job")
        logger.info("Saved a job for run %s of %s.", result.run_id, result.repository)
        return answer(202, "saved", "The job is waiting.")

    return app


async def _read_limited(request: Request) -> bytes | None:
    """The message exactly as it arrived, or None if it is too large."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            return None
    return bytes(body)
