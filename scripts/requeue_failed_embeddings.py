"""
scripts/requeue_failed_embeddings.py
-------------------------------------
Operations script: find documents whose embeddings are FAILED or stuck in
PENDING/PROCESSING and re-enqueue them into the Celery embedding queue.

Usage
-----
    # Dry run (inspect only, no tasks enqueued)
    python scripts/requeue_failed_embeddings.py --dry-run

    # Re-queue all FAILED documents
    python scripts/requeue_failed_embeddings.py --status FAILED

    # Re-queue PENDING documents older than 30 minutes (likely stuck)
    python scripts/requeue_failed_embeddings.py --status PENDING --older-than-minutes 30

    # Re-queue PROCESSING documents older than 20 minutes (worker likely died)
    python scripts/requeue_failed_embeddings.py --status PROCESSING --older-than-minutes 20

    # Reset retry counter before requeuing (e.g. after fixing a bug)
    python scripts/requeue_failed_embeddings.py --status FAILED --reset-retries

Environment
-----------
Requires the same env vars as the app:
    MONGODB_URI, MONGODB_DB_NAME, REDIS_URL, AZURE_* (for EmbeddingService)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
)
logger = logging.getLogger(__name__)


async def _init_db() -> None:
    from motor.motor_asyncio import AsyncIOMotorClient
    from beanie import init_beanie
    from app.models.document import DocumentMetadata

    client = AsyncIOMotorClient(os.getenv("MONGODB_URI", "mongodb://localhost:27017"))
    await init_beanie(
        database=client[os.getenv("MONGODB_DB_NAME", "app_db")],
        document_models=[DocumentMetadata],
    )


async def _requeue(
    *,
    status: str,
    older_than_minutes: int,
    dry_run: bool,
    reset_retries: bool,
) -> None:
    from app.models.document import DocumentMetadata, EmbeddingStatus

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)

    query_filter: dict = {"embedding_status": status}
    if older_than_minutes > 0:
        query_filter["uploaded_at"] = {"$lt": cutoff}

    docs = await DocumentMetadata.find(query_filter).to_list()

    if not docs:
        logger.info("No documents found matching status=%s older_than=%dm", status, older_than_minutes)
        return

    logger.info(
        "Found %d document(s) with embedding_status=%s%s",
        len(docs),
        status,
        f" older than {older_than_minutes}m" if older_than_minutes else "",
    )

    if dry_run:
        for doc in docs:
            logger.info(
                "  [DRY-RUN] Would requeue document_id=%s user=%s retries=%d",
                doc.document_id, doc.user_id, doc.embedding_retry_count,
            )
        return

    from app.tasks.embedding_tasks import generate_document_embeddings

    enqueued = 0
    for doc in docs:
        try:
            if reset_retries:
                doc.embedding_retry_count = 0
                await doc.save()

            # Reset to PENDING so the UI reflects "waiting" not "failed"
            doc.embedding_status = EmbeddingStatus.PENDING
            doc.embedding_error  = None
            await doc.save()

            generate_document_embeddings.apply_async(
                kwargs={
                    "document_id":  doc.document_id,
                    "user_id":      doc.user_id,
                    "tenant_id":    doc.tenant_id,
                    "filename":     doc.original_filename,
                    "text_content": doc.extracted_content or "",
                },
                queue="embeddings",
                countdown=1,
            )
            enqueued += 1
            logger.info("Enqueued document_id=%s", doc.document_id)
        except Exception as exc:
            logger.error("Failed to enqueue document_id=%s: %s", doc.document_id, exc)

    logger.info("Done. Enqueued %d / %d documents.", enqueued, len(docs))


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Re-queue failed/stuck embedding tasks.")
    p.add_argument(
        "--status",
        choices=["FAILED", "PENDING", "PROCESSING"],
        default="FAILED",
        help="Which embedding_status to target (default: FAILED)",
    )
    p.add_argument(
        "--older-than-minutes",
        type=int,
        default=0,
        metavar="N",
        help="Only process documents uploaded more than N minutes ago (0 = all)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would happen without actually enqueuing tasks",
    )
    p.add_argument(
        "--reset-retries",
        action="store_true",
        help="Zero out embedding_retry_count before re-queuing",
    )
    return p.parse_args()


async def _main() -> None:
    args = _parse_args()
    await _init_db()
    await _requeue(
        status=args.status,
        older_than_minutes=args.older_than_minutes,
        dry_run=args.dry_run,
        reset_retries=args.reset_retries,
    )


if __name__ == "__main__":
    # Ensure project root is on sys.path when running directly
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    asyncio.run(_main())