import time
import hashlib
import logging
from typing import Callable

from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

logger = logging.getLogger(__name__)

# Requests per minute per key
RATE_LIMITS = {
    "default":          100,
    "auth":              10,
    "marketplace":       20,
    "draft_generation":  20,   
    "job_status":       120,  
}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Redis-backed sliding-window rate limiter (1-minute windows).

    Keys:
      - IP-based:   ratelimit:ip:{ip_address}
      - User-based: ratelimit:user:{user_id}   (when request.state.user_id is set)
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.url.path in ("/health", "/health/ready"):
            return await call_next(request)

        path = request.url.path
        if "/auth" in path:
            category = "auth"
        elif "/marketplace" in path:
            category = "marketplace"
        elif "/draft/job-status" in path:
            category = "job_status"
        elif "/draft/generate" in path or "/draft/start-generation" in path:
            category = "draft_generation"
        else:
            category = "default"

        limit = RATE_LIMITS[category]
        client_ip = request.client.host if request.client else "unknown"

        try:
            from app.services.redis_service import redis_service

            if not redis_service.is_connected:
                logger.warning("Redis unavailable for rate limiting on %s — allowing", path)
                return await call_next(request)

            user_id_for_key = None
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                # Use the raw token as the key — no need to decode, just fingerprint it
                token_hash = hashlib.sha256(auth_header[7:].encode()).hexdigest()[:16]
                user_id_for_key = f"token:{token_hash}"
            elif hasattr(request.state, "user_id"):
                user_id_for_key = f"user:{request.state.user_id}"
            
            rate_key = (
                f"ratelimit:{user_id_for_key}"
                if user_id_for_key
                else f"ratelimit:ip:{client_ip}"
            )

            current = await redis_service.client.incr(rate_key)
            if current == 1:
                # First request in this window — set a 60-second TTL.
                await redis_service.client.expire(rate_key, 60)

            # Compute reset time as a real Unix timestamp.
            ttl = await redis_service.client.ttl(rate_key)
            reset_at = int(time.time()) + max(ttl, 0)

            if current > limit:
                logger.warning(
                    "Rate limit exceeded: key=%s limit=%d current=%d",
                    rate_key, limit, current,
                )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded. Maximum {limit} requests per minute.",
                    headers={
                        "Retry-After": str(max(ttl, 1)),
                        "X-RateLimit-Limit": str(limit),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(reset_at),
                    },
                )

            response = await call_next(request)
            response.headers["X-RateLimit-Limit"] = str(limit)
            response.headers["X-RateLimit-Remaining"] = str(max(0, limit - current))
            response.headers["X-RateLimit-Reset"] = str(reset_at)
            return response

        except HTTPException:
            raise
        except Exception as exc:
            logger.error("Rate limiting error: %s — allowing request", exc, exc_info=True)
            return await call_next(request)