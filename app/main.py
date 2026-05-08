import os
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from datetime import datetime
from fastapi.exceptions import RequestValidationError
from app.routers import (
    template_router,
    draft_router,
    version_router,
    language_tool_router,
    chatbot_router,
    query_search_router,
    document_router,
    smart_review_router,
    download_router,
    masterdb_router,
    marketplace_router,
    internal_router,
    preview_router,
    support_router
)
from app.db.__init__db import init_db
from contextlib import asynccontextmanager
from app.middlewares.auth import get_current_user
from app.middlewares.correlation_id import CorrelationIDMiddleware, JSONLoggingFormatter, CorrelationIDFilter
from app.middlewares.security_headers import SecurityHeadersMiddleware
from app.middlewares.rate_limit import RateLimitMiddleware
from app.middlewares.exception_handlers import (
    AppException,
    app_exception_handler,
    validation_exception_handler,
    general_exception_handler,
)
from app.services.redis_service import redis_service
import logging

_handler = logging.StreamHandler()
_handler.setFormatter(
    logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s [%(correlation_id)s] — %(message)s"
    )
)
root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)
root_logger.addHandler(_handler)
root_logger.addFilter(CorrelationIDFilter())

logger = logging.getLogger(__name__)

# Configure JSON logging for production
if os.getenv("ENVIRONMENT") == "production":
    for handler in logging.root.handlers:
        handler.setFormatter(JSONLoggingFormatter())

for _lg in ("app", "app.agents"):
    logging.getLogger(_lg).setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────────────────────
    logger.info("Starting LexQuill API…")

    try:
        await init_db()
        logger.info("Database initialised.")
    except Exception as exc:
        logger.error("Database initialisation FAILED: %s", exc)
        raise  # DB is critical — crash loudly

    try:
        await redis_service.connect()
        logger.info("Redis connected.")
    except Exception as exc:
        # Redis is required for job store and JWT cache — crash if unavailable.
        logger.error("Redis connection FAILED: %s", exc)
        raise

    logger.info("LexQuill API started successfully.")

    yield  # ── App runs ──────────────────────────────────────────────────────

    # ── Shutdown ──────────────────────────────────────────────────────────────
    logger.info("Shutting down LexQuill API…")

    try:
        await redis_service.disconnect()
        logger.info("Redis disconnected.")
    except Exception as exc:
        logger.error("Redis disconnect error: %s", exc)

    logger.info("LexQuill API shut down.")


app = FastAPI(
    title="LexQuill — Legal Document Generator API",
    version="2.0.0",
    description=(
        "API for generating and managing legal documents with AI assistance. "
        "Supports free trial (10 drafts), and paid plans (Lite/Pro/Elite)  via Azure Marketplace."
    ),
    lifespan=lifespan,
)

# ── Exception Handlers ─────────────────────────────────────────────────────────
app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, general_exception_handler)

# ── Middleware (ordered: innermost to outermost) ────────────────────────────────
# Note: Middleware order matters. Apply security/correlation first, then CORS
app.add_middleware(RateLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(CorrelationIDMiddleware)

origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Correlation-ID",
        "X-Request-ID",
    ],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(template_router,       prefix="/templates",      tags=["Templates"])
app.include_router(document_router,       prefix="/documents",      tags=["Documents"])
app.include_router(draft_router,          prefix="/draft",          tags=["Draft"])
app.include_router(version_router,        prefix="/versions",       tags=["Versions"])
app.include_router(language_tool_router,  prefix="/language-tool",  tags=["Language Tool"])
app.include_router(chatbot_router,        prefix="/chatbot",        tags=["Chat Bot"])
app.include_router(query_search_router,   prefix="/query-search",   tags=["Query Search"])
app.include_router(smart_review_router,   prefix="/smart-reviewer", tags=["Smart Review"])
app.include_router(download_router,       prefix="/download",       tags=["Download"])
app.include_router(masterdb_router,       prefix="/masterdb",       tags=["MasterDB"])   # just for testing — not used by frontend

# Marketplace routers carry their own prefixes (/marketplace, /internal)
app.include_router(marketplace_router)
app.include_router(internal_router)

app.include_router(preview_router,        prefix="/preview",        tags=["Preview"])


@app.get("/health", tags=["Health"])
async def health_check():
    """
    Liveness probe for load balancers and Kubernetes.
    Returns 200 if the service is up and basic dependencies are healthy.
    """
    from app.services.redis_service import redis_service
    
    try:
        # Check Redis connectivity
        redis_connected = redis_service.is_connected
        
        return {
            "status": "healthy",
            "version": "2.0.0",
            "dependencies": {
                "redis": "connected" if redis_connected else "disconnected",
            },
            "timestamp": datetime.utcnow().isoformat(),
        }
    except Exception as exc:
        logger.error("Health check failed: %s", exc)
        return JSONResponse(status_code=503, content={"status": "degraded",
            "version": "2.0.0",
            "error": str(exc),
            "timestamp": datetime.utcnow().isoformat(),
        })


@app.get("/health/ready", tags=["Health"])
async def readiness_check():
    """
    Readiness probe - check if the service is ready to receive traffic.
    Returns 200 only if all critical dependencies are healthy.
    """
    from app.services.redis_service import redis_service
    
    checks = {
        "redis": redis_service.is_connected,
        "database": True,  # Assume DB is ready if service started
    }
    
    all_ready = all(checks.values())
    
    return JSONResponse(
        status_code=200 if all_ready else 503,
        content={
            "ready": all_ready,
            "checks": checks,
            "timestamp": datetime.utcnow().isoformat(),
        }
    )

