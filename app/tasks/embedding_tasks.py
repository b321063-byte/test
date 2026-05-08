from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from celery import Task
from celery.exceptions import MaxRetriesExceededError, SoftTimeLimitExceeded

from app.celery_app import celery_app
from app.models.document import EmbeddingStatus

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _loop() -> asyncio.AbstractEventLoop:
    """Return the event loop that was set up in worker_process_init."""
    return asyncio.get_event_loop()


async def _update_status(
    document_id: str,
    status: EmbeddingStatus,
    *,
    error: Optional[str] = None,
    increment_retry: bool = False,
) -> None:
    """
    Atomic status update.  Uses find_one + in-place mutation rather than
    update_one so Beanie's validation runs on the written values.
    """
    from app.models.document import DocumentMetadata  # late import — Beanie ready

    doc = await DocumentMetadata.find_one(DocumentMetadata.document_id == document_id)
    if doc is None:
        logger.warning("_update_status: document %s not found in Mongo.", document_id)
        return

    doc.embedding_status = status
    if error is not None:
        doc.embedding_error = error[:1_000]
    if status is EmbeddingStatus.COMPLETED:
        doc.embeddings_generated_at = datetime.now(timezone.utc)
        doc.embedding_error = None   # clear any previous error on success
    if increment_retry:
        doc.embedding_retry_count = (doc.embedding_retry_count or 0) + 1

    await doc.save()
    logger.debug("Document %s → embedding_status=%s", document_id, status)


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.tasks.embedding_tasks.generate_document_embeddings",
    queue="embeddings",
    # Per-task overrides (celery_app.conf has globals):
    max_retries=3,
    default_retry_delay=30,      # base back-off; Celery doubles on each retry
    acks_late=True,
    reject_on_worker_lost=True,
    # Soft limit is set globally in celery_app; task can also override:
    # soft_time_limit=600,
)
def generate_document_embeddings(
    self: Task,
    *,
    document_id: str,
    user_id: str,
    tenant_id: str,
    filename: str,
    text_content: str,
) -> dict:
    """
    Generate embeddings for *text_content* and persist them in Azure AI Search.

    All kwargs (never positional args) so JSON serialisation is unambiguous.
    """
    try:
        loop = _loop()
    except RuntimeError as e:
        logger.error("Failed to get event loop: %s", e)
        return {"status": "failed", "reason": "event_loop_error", "document_id": document_id, "error": str(e)}
    
    attempt = self.request.retries + 1
    logger.info(
        "Embedding task START document=%s attempt=%d/%d",
        document_id, attempt, self.max_retries + 1,
    )

    try:
        # ── Guard: nothing to embed ───────────────────────────────────────────
        if not text_content or not text_content.strip():
            logger.warning(
                "Document %s has no extractable text — marking COMPLETED (skipped).",
                document_id,
            )
            try:
                loop.run_until_complete(
                    _update_status(document_id, EmbeddingStatus.COMPLETED)
                )
            except Exception as e:
                logger.warning("Could not update status to MongoDB for document %s: %s", document_id, e)
            return {"status": "skipped", "reason": "no_text_content", "document_id": document_id}

        # ── Mark PROCESSING ───────────────────────────────────────────────────
        try:
            loop.run_until_complete(
                _update_status(
                    document_id,
                    EmbeddingStatus.PROCESSING,
                    increment_retry=(attempt > 1),   # don't count the first attempt as a retry
                )
            )
        except Exception as e:
            logger.warning("Could not mark document as PROCESSING in MongoDB: %s", e)

        # ── Run embedding service ─────────────────────────────────────────────
        # Imported here so the module loads without Azure credentials at
        # worker startup — credentials are validated inside __init__.
        from app.services.embedding_service import EmbeddingService

        svc    = EmbeddingService()
        result = loop.run_until_complete(
            svc.generate_and_store_embeddings(
                user_id=user_id,
                tenant_id=tenant_id,
                document_id=document_id,
                filename=filename,
                text_content=text_content,
            )
        )

        # ── Success ───────────────────────────────────────────────────────────
        try:
            loop.run_until_complete(
                _update_status(document_id, EmbeddingStatus.COMPLETED)
            )
        except Exception as e:
            logger.warning("Could not mark document as COMPLETED in MongoDB: %s", e)
        
        logger.info(
            "Embedding task DONE document=%s chunks=%s embeddings=%s",
            document_id,
            result.get("chunks_processed", "?"),
            result.get("embeddings_generated", "?"),
        )
        return {
            **result,
            "document_id": document_id,
            "status": "completed",
        }

    except SoftTimeLimitExceeded:
        # Worker is about to be killed — mark FAILED immediately so the hard
        # SIGKILL doesn't leave the document stuck in PROCESSING.
        msg = f"Task exceeded soft time limit on attempt {attempt}"
        logger.error("Embedding task TIMEOUT document=%s: %s", document_id, msg)
        loop.run_until_complete(
            _update_status(
                document_id, EmbeddingStatus.FAILED,
                error=msg, increment_retry=True,
            )
        )
        # Do NOT retry on timeout — the text is likely too large or the service
        # is degraded.  Let ops decide whether to re-enqueue manually.
        return {"status": "failed", "reason": "soft_time_limit", "document_id": document_id}

    except Exception as exc:
        logger.exception(
            "Embedding task FAILED document=%s attempt=%d/%d: %s",
            document_id, attempt, self.max_retries + 1, exc,
        )

        if self.request.retries < self.max_retries:
            # Exponential back-off: 30 s, 60 s, 120 s
            countdown = self.default_retry_delay * (2 ** self.request.retries)
            logger.info(
                "Scheduling retry %d/%d for document=%s in %ds",
                attempt, self.max_retries, document_id, countdown,
            )
            # Reset to PENDING between retries so the UI doesn't show PROCESSING
            # for a document that is waiting in the queue.
            loop.run_until_complete(
                _update_status(document_id, EmbeddingStatus.PENDING)
            )
            raise self.retry(exc=exc, countdown=countdown)

        # All retries exhausted.
        loop.run_until_complete(
            _update_status(
                document_id, EmbeddingStatus.FAILED,
                error=str(exc), increment_retry=True,
            )
        )
        return {
            "status": "failed",
            "error": str(exc),
            "document_id": document_id,
            "attempts": attempt,
        }


# ---------------------------------------------------------------------------
# Periodic Tasks (Celery Beat)
# ---------------------------------------------------------------------------

@celery_app.task(
    name="app.tasks.embedding_tasks.retry_failed_events",
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=600,
)
def retry_failed_events(self) -> dict:
    """
    Retries all pending/error metered billing events from the past 23 hours.
    Runs hourly via Celery Beat.
    """
    from app.services.metered_billing_service import retry_failed_events as billing_retry
    
    loop = _loop()
    try:
        return loop.run_until_complete(billing_retry())
    except Exception as exc:
        logger.error("Periodic task retry_failed_events failed: %s", exc)
        raise


@celery_app.task(
    name="app.tasks.embedding_tasks.reset_monthly_counters",
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=600,
)
def reset_monthly_counters(self) -> dict:
    """
    Resets drafts_used counters for all active paid subscriptions on the 1st of each month.
    Runs monthly via Celery Beat as a belt-and-suspenders backup to lazy reset in trial_guard.
    """
    from app.services.metered_billing_service import reset_monthly_counters as billing_reset
    
    loop = _loop()
    try:
        return loop.run_until_complete(billing_reset())
    except Exception as exc:
        logger.error("Periodic task reset_monthly_counters failed: %s", exc)
        raise