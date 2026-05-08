from __future__ import annotations

import os

from celery import Celery
from celery.signals import worker_process_init, worker_process_shutdown
from kombu import Queue

REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

celery_app = Celery(
    "legal_doc_worker",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["app.tasks.embedding_tasks"],
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

celery_app.conf.update(
    # ── Serialisation ─────────────────────────────────────────────────────────
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],

    # ── Worker Pool (Python 3.13 compatibility) ───────────────────────────────
    # Use threads instead of fork to avoid billiard compatibility issues
    worker_pool="solo",  # Single-threaded; can also use "threads"

    # ── Queues ────────────────────────────────────────────────────────────────
    # Dedicated queue so embedding work never starves other tasks.
    task_default_queue="embeddings",
    task_queues=(
        Queue("embeddings"),
        Queue("celery"),          # default fallback
    ),

    # ── Reliability ───────────────────────────────────────────────────────────
    task_acks_late=True,              # ack only after task returns/raises
    task_reject_on_worker_lost=True,  # re-queue if worker dies mid-task
    worker_prefetch_multiplier=1,     # fetch one task at a time (back-pressure)

    # ── Results ───────────────────────────────────────────────────────────────
    result_expires=86_400,            # keep results 24 h (aids debugging)
    result_backend_transport_options={
        "retry_policy": {
            "timeout": 5.0,
        }
    },

    # ── Retry defaults (tasks override per-task) ──────────────────────────────
    task_default_retry_delay=30,
    task_max_retries=3,

    # ── Time limits ───────────────────────────────────────────────────────────
    # Embedding a large PDF (1 000+ pages) can take minutes.
    task_soft_time_limit=600,   # sends SoftTimeLimitExceeded after 10 min
    task_time_limit=660,        # SIGKILL after 11 min (hard guard)

    # ── Timezone ──────────────────────────────────────────────────────────────
    timezone="UTC",
    enable_utc=True,

    # ── Broker connection resiliency ──────────────────────────────────────────
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=10,
    broker_transport_options={
        "visibility_timeout": 43_200,   # 12 h — must exceed task_time_limit
        "socket_timeout": 15,
        "socket_connect_timeout": 15,
    },
    # ── Celery Beat (periodic tasks) ───────────────────────────────────────────
    beat_schedule={
        
    },)

# ---------------------------------------------------------------------------
# Worker lifecycle hooks — initialise/teardown per-process resources
# ---------------------------------------------------------------------------

@worker_process_init.connect
def _worker_process_init(**_kwargs) -> None:  # type: ignore[no-untyped-def]
    """
    Called once in each worker *process* after fork.
    Safe place to open DB connections that must not be shared across forks.
    """
    import asyncio
    import logging
    import os

    logger = logging.getLogger(__name__)

    async def _boot() -> None:
        from motor.motor_asyncio import AsyncIOMotorClient
        from beanie import init_beanie
        from app.models.document import DocumentMetadata

        mongo_uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
        db_name   = os.getenv("MONGODB_DB_NAME", "app_db")

        client = AsyncIOMotorClient(
            mongo_uri,
            serverSelectionTimeoutMS=10_000,
            connectTimeoutMS=10_000,
        )
        await init_beanie(database=client[db_name], document_models=[DocumentMetadata])
        # Stash client so shutdown hook can close it cleanly.
        _worker_process_init._mongo_client = client  # type: ignore[attr-defined]
        logger.info("Worker process: Beanie initialised (db=%s, pid=%s)", db_name, os.getpid())

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(_boot())


@worker_process_shutdown.connect
def _worker_process_shutdown(**_kwargs) -> None:  # type: ignore[no-untyped-def]
    """Close Mongo connection gracefully on worker process exit."""
    import logging
    logger = logging.getLogger(__name__)
    client = getattr(_worker_process_init, "_mongo_client", None)
    if client is not None:
        client.close()
        logger.info("Worker process: Mongo connection closed.")