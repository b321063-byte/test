"""
app/utils/request_verifier.py

Verifies HMAC-SHA256 signed requests from the Function App Router.
Drop-in replacement for raw X-Internal-Secret header checking.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time

from fastapi import Request, HTTPException

logger = logging.getLogger(__name__)

INTERNAL_SECRET      = os.getenv("INTERNAL_SECRET", "")
SIGNATURE_WINDOW     = 300   # 5 minutes


async def verify_internal_request(request: Request) -> None:
    """
    FastAPI dependency that verifies the HMAC signature on internal
    router → backend requests.

    Raises HTTP 401 if signature is missing, invalid, or expired.
    Raises HTTP 500 if INTERNAL_SECRET is not configured.
    """
    if not INTERNAL_SECRET:
        logger.error("INTERNAL_SECRET is not configured on this backend.")
        raise HTTPException(status_code=500, detail="Server misconfiguration.")

    signature = request.headers.get("X-Internal-Signature", "")
    timestamp  = request.headers.get("X-Internal-Timestamp", "")

    if not signature or not timestamp:
        logger.warning(
            "Internal request rejected — missing signature headers "
            "path=%s", request.url.path,
        )
        raise HTTPException(
            status_code=401,
            detail="Missing X-Internal-Signature or X-Internal-Timestamp.",
        )

    # ── Timestamp freshness check ─────────────────────────────────────────────
    try:
        request_time = int(timestamp)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid X-Internal-Timestamp.")

    age = abs(int(time.time()) - request_time)
    if age > SIGNATURE_WINDOW:
        logger.warning(
            "Internal request rejected — timestamp too old "
            "age=%ds path=%s", age, request.url.path,
        )
        raise HTTPException(
            status_code=401,
            detail=f"Request expired (age={age}s). Check clock sync.",
        )

    # ── Recompute expected signature ──────────────────────────────────────────
    method  = request.method.upper()
    path    = request.url.path
    message = f"{timestamp}:{method}:{path}"

    expected = hmac.new(
        INTERNAL_SECRET.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # ── Constant-time comparison ──────────────────────────────────────────────
    if not hmac.compare_digest(expected, signature):
        logger.warning(
            "Internal request rejected — signature mismatch path=%s",
            request.url.path,
        )
        raise HTTPException(status_code=401, detail="Invalid signature.")

    logger.debug(
        "Internal request verified: method=%s path=%s age=%ds",
        method, path, age,
    )