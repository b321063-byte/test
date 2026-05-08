import os
import logging

from fastapi import HTTPException, status

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Subscription gate
# ─────────────────────────────────────────────────────────────────────────────

async def check_subscription_active(tenant_id: str):
    """
    Looks up an active subscription by tenant_id in THIS backend's DB.

    In development mode, logs a warning and returns None instead of raising
    so the app works without a real Azure subscription.

    Returns the MarketplaceSubscription document or None (dev mode only).
    Raises HTTP 403 if no active subscription is found in production.
    """
    from app.models.subscription import MarketplaceSubscription

    sub = await MarketplaceSubscription.find_one(
        MarketplaceSubscription.tenant_id == tenant_id,
        MarketplaceSubscription.is_active == True,
    )

    if sub is None:
        if os.getenv("ENVIRONMENT") == "development":
            logger.warning(
                "DEV MODE: allowing login without active subscription "
                "(tenant=%s)", tenant_id
            )
            return None

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active subscription found for your organisation. "
                   "Please complete your Azure Marketplace subscription.",
        )

    return sub


# ─────────────────────────────────────────────────────────────────────────────
# Seat reservation / release (Redis-backed, DB fallback)
# ─────────────────────────────────────────────────────────────────────────────

async def reserve_seat(tenant_id: str, azure_oid: str, max_seats: int) -> bool:
    """
    Atomically reserves a seat for a new user.
    Returns True if the seat was granted, False if the limit is reached.
    """
    from app.services.redis_service import redis_service
    from app.models.user import User

    seat_key = f"tenant:seats:{tenant_id}"
    user_set  = f"{seat_key}:users"

    try:
        client = redis_service.client

        if await client.sismember(user_set, azure_oid):
            return True  # Already counted — idempotent

        current = await client.incr(seat_key)

        if current > max_seats:
            await client.decr(seat_key)
            return False

        await client.sadd(user_set, azure_oid)
        return True

    except Exception as exc:
        logger.error("Redis seat reservation failed, falling back to DB: %s", exc)
        count = await User.find(User.tenant_id == tenant_id).count()
        return count < max_seats


async def release_seat(tenant_id: str, azure_oid: str) -> None:
    """Releases a seat when a user is deleted."""
    from app.services.redis_service import redis_service

    seat_key = f"tenant:seats:{tenant_id}"
    user_set  = f"{seat_key}:users"

    try:
        client  = redis_service.client
        removed = await client.srem(user_set, azure_oid)
        if removed:
            await client.decr(seat_key)
    except Exception as exc:
        logger.error("Seat release failed for user %s: %s", azure_oid, exc)


async def reconcile_seats() -> None:
    """
    Periodic reconciliation: recalculate seat counts from DB.
    Run as a background job (nightly via APScheduler).
    """
    from app.models.user import User
    from app.services.redis_service import redis_service

    tenants = await User.distinct("tenant_id")
    for tenant_id in tenants:
        actual = await User.find(User.tenant_id == tenant_id).count()
        await redis_service.client.set(f"tenant:seats:{tenant_id}", actual)
        logger.info("Reconciled seats for tenant %s: %d", tenant_id, actual)