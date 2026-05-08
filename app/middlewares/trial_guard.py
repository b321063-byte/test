"""
app/middlewares/trial_guard.py
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Enforces per-USER draft quotas.

Billing cadence is determined by MarketplaceSubscription.term_unit:
  "P1M"  →  monthly plan  (counter resets every month)
  "P1Y"  →  yearly plan   (counter resets once per year)
  None   →  free trial     (never resets)

Plan IDs no longer encode the cadence — use sub.term_unit exclusively.
"""

import logging
import os
from calendar import monthrange
from datetime import datetime
from typing import Optional

from beanie import PydanticObjectId
from fastapi import Depends, HTTPException, status

from app.middlewares.auth import get_current_user
from app.models.subscription import (
    MarketplaceSubscription,
    PlanTier,
    PLAN_DISPLAY,
    TERM_MONTHLY,
    TERM_YEARLY,
    get_plan_drafts,
)
from app.models.user import User

logger      = logging.getLogger(__name__)
ENVIRONMENT = os.getenv("ENVIRONMENT", "production")


# ─────────────────────────────────────────────────────────────────────────────
# Term-unit helpers  (replaces YEARLY_PLANS / MONTHLY_PLANS frozensets)
# ─────────────────────────────────────────────────────────────────────────────

def _is_yearly(sub: MarketplaceSubscription) -> bool:
    return sub.term_unit == TERM_YEARLY


def _cycle_label(sub: MarketplaceSubscription) -> str:
    return "year" if _is_yearly(sub) else "month"


def _is_free_trial(sub: MarketplaceSubscription) -> bool:
    return PlanTier(sub.plan_tier) == PlanTier.FREE_TRIAL


# ─────────────────────────────────────────────────────────────────────────────
# Date arithmetic helpers
# ─────────────────────────────────────────────────────────────────────────────

def _add_one_month(dt: datetime) -> datetime:
    month = dt.month + 1
    year  = dt.year
    if month > 12:
        month = 1
        year += 1
    last_day = monthrange(year, month)[1]
    return dt.replace(year=year, month=month, day=min(dt.day, last_day))


def _add_one_year(dt: datetime) -> datetime:
    try:
        return dt.replace(year=dt.year + 1)
    except ValueError:
        return dt.replace(year=dt.year + 1, day=28)


def _next_reset(sub: MarketplaceSubscription) -> datetime | None:
    """
    When does the current billing cycle end?
    Driven by term_unit, not plan name.
    """
    if _is_free_trial(sub) or sub.cycle_start is None:
        return None
    if _is_yearly(sub):
        return _add_one_year(sub.cycle_start)
    return _add_one_month(sub.cycle_start)   # P1M or unknown → monthly


def _user_limit_message(user: User, sub: MarketplaceSubscription) -> str:
    label = _cycle_label(sub)
    if _is_free_trial(sub):
        return (
            f"You have used all {user.draft_include} free trial drafts. "
            "Please upgrade to a paid plan to continue."
        )
    return (
        f"You have used all {user.draft_include} drafts in your plan this {label}. "
        "Please upgrade your plan or wait for your quota to reset."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Subscription helpers
# ─────────────────────────────────────────────────────────────────────────────

async def _get_active_sub(tenant_id: str) -> MarketplaceSubscription | None:
    return await MarketplaceSubscription.find_one(
        MarketplaceSubscription.tenant_id == tenant_id,
        MarketplaceSubscription.is_active == True,
    )


async def _maybe_reset_cycle(sub: MarketplaceSubscription) -> MarketplaceSubscription:
    """
    Lazily advances the subscription's billing cycle if it has expired.
    Updates sub.cycle_start — the authoritative reset watermark for all users.
    """
    if sub.cycle_start is None or _is_free_trial(sub):
        return sub

    now             = datetime.utcnow()
    new_cycle_start = sub.cycle_start
    did_reset       = False
    iterations      = 0

    while True:
        # Build a temporary mock to reuse _next_reset()
        next_reset_dt = (
            _add_one_year(new_cycle_start)
            if _is_yearly(sub)
            else _add_one_month(new_cycle_start)
        )
        if next_reset_dt > now:
            break
        new_cycle_start = next_reset_dt
        did_reset       = True
        iterations     += 1
        if iterations > 200:
            logger.error("Reset loop safety limit hit for sub=%s", sub.subscription_id)
            break

    if did_reset:
        sub.drafts_used   = 0
        sub.cycle_start   = new_cycle_start
        sub.cycle_month   = new_cycle_start.month
        sub.last_modified = now
        await sub.save()

        next_dt = (
            _add_one_year(new_cycle_start)
            if _is_yearly(sub)
            else _add_one_month(new_cycle_start)
        )
        logger.info(
            "Subscription cycle reset: tenant=%s plan=%s term=%s "
            "new_cycle_start=%s next_reset=%s",
            sub.tenant_id, sub.plan_tier, sub.term_unit,
            new_cycle_start.strftime("%Y-%m-%d"),
            next_dt.strftime("%Y-%m-%d"),
        )

    return sub


# ─────────────────────────────────────────────────────────────────────────────
# Per-user reset helper
# ─────────────────────────────────────────────────────────────────────────────

async def _maybe_reset_user_cycle(
    user: User,
    sub: MarketplaceSubscription,
) -> User:
    """
    Resets a user's draft counter when the subscription cycle has advanced
    past the user's last reset date.

    Also re-syncs draft_include whenever the plan/term changes.
    """
    if _is_free_trial(sub) or sub.cycle_start is None:
        return user

    needs_reset = (
        user.draft_cycle_start is None
        or user.draft_cycle_start < sub.cycle_start
    )

    tier = PlanTier(sub.plan_tier)
    correct_include = get_plan_drafts(tier, sub.term_unit)
    include_changed = user.draft_include != correct_include

    if needs_reset or include_changed:
        if needs_reset:
            user.draft_used = 0
            logger.info(
                "User draft counter reset: user=%s tenant=%s plan=%s term=%s "
                "new_cycle_start=%s",
                str(user.id), user.tenant_id, sub.plan_tier, sub.term_unit,
                sub.cycle_start.strftime("%Y-%m-%d"),
            )
        if include_changed:
            logger.info(
                "User draft_include synced: user=%s %d→%d",
                str(user.id), user.draft_include, correct_include,
            )
        user.draft_cycle_start = sub.cycle_start
        user.draft_include     = correct_include
        await user.save()

    return user


async def _get_user_by_id(user_id: str) -> User | None:
    try:
        return await User.get(PydanticObjectId(user_id))
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────
# FastAPI dependencies
# ─────────────────────────────────────────────────────────────────────────────

async def check_draft_creation_allowed(
    current_user: dict = Depends(get_current_user),
) -> dict:
    """
    Guard on every draft creation endpoint.

    1. Active subscription must exist for the tenant.
    2. Lazily reset subscription cycle if expired.
    3. Fetch User document.
    4. Lazily reset user's counter if subscription cycle advanced.
    5. Block if this user has exhausted their personal quota.

    One user being blocked has zero effect on other users in the same tenant.
    """
    if ENVIRONMENT == "development":
        return current_user

    tenant_id = current_user["tenant_id"]
    user_id   = current_user["id"]

    sub = await _get_active_sub(tenant_id)
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code":    "NO_SUBSCRIPTION",
                "error_message": "No active subscription found for your organisation.",
            },
        )

    sub  = await _maybe_reset_cycle(sub)
    user = await _get_user_by_id(user_id)

    if user is None:
        logger.error("User not found in DB: id=%s", user_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="User record not found.",
        )

    user = await _maybe_reset_user_cycle(user, sub)

    if user.draft_used >= user.draft_include:
        error_code = (
            "TRIAL_LIMIT_REACHED"
            if _is_free_trial(sub)
            else "USER_LIMIT_REACHED"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code":      error_code,
                "error_message":   _user_limit_message(user, sub),
                "drafts_used":     user.draft_used,
                "drafts_include":  user.draft_include,
                "plan_tier":       sub.plan_tier,
                "term_unit":       sub.term_unit,
                "next_reset_date": (
                    _next_reset(sub).strftime("%Y-%m-%d")
                    if _next_reset(sub) else None
                ),
            },
        )

    return current_user


async def check_editing_allowed(
    current_user: dict = Depends(get_current_user),
) -> dict:
    """All users can edit existing drafts — quota only gates NEW draft creation."""
    return current_user


async def increment_drafts_used(
    tenant_id: str,
    user_id: str,
    draft_id: str = None,
) -> dict:
    """
    Called after every successful draft creation.
    Increments both the tenant aggregate and the user's personal counter.
    Returns the user's updated stats (used directly in the API response so
    the frontend needs no extra round-trip to refresh the quota display).
    """
    sub = await _get_active_sub(tenant_id)
    if sub is None:
        return {"drafts_used": 0, "draft_include": 10, "drafts_remaining": 10}

    sub = await _maybe_reset_cycle(sub)

    # ── Tenant aggregate ──────────────────────────────────────────────────
    sub.drafts_used  += 1
    sub.last_modified = datetime.utcnow()
    await sub.save()

    # ── User counter ──────────────────────────────────────────────────────
    user = await _get_user_by_id(user_id)
    if user:
        user = await _maybe_reset_user_cycle(user, sub)
        user.draft_used += 1
        await user.save()
        user_used    = user.draft_used
        user_include = user.draft_include
    else:
        logger.error("increment_drafts_used: User not found id=%s", user_id)
        user_used    = sub.drafts_used
        user_include = sub.included_drafts

    tier    = PlanTier(sub.plan_tier)
    display = PLAN_DISPLAY.get(tier, {})
    nr      = _next_reset(sub)

    return {
        # User-level (drives UI)
        "drafts_used":      user_used,
        "draft_include":    user_include,
        "drafts_remaining": max(0, user_include - user_used),
        "cycle_label":      _cycle_label(sub),
        "plan_tier":        sub.plan_tier,
        "term_unit":        sub.term_unit,
        "plan_name":        display.get("name", sub.plan_tier),
        "next_reset_date":  nr.strftime("%Y-%m-%d") if nr else None,
        # Tenant aggregate (for admin/reporting)
        "tenant_drafts_used":    sub.drafts_used,
        "tenant_drafts_include": sub.included_drafts,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Bulk sync after plan / term change
# ─────────────────────────────────────────────────────────────────────────────

async def sync_tenant_users_to_plan(
    tenant_id: str,
    new_tier: PlanTier,
    new_term_unit: Optional[str],
    new_cycle_start: datetime,
    reset_counters: bool = True,
) -> int:
    """
    Called from marketplace_router after activation or a ChangePlan webhook.
    Updates every user in the tenant with the correct draft_include for the
    new plan + term combination, and optionally resets their counters.
    """
    new_include = get_plan_drafts(new_tier, new_term_unit)
    users       = await User.find(User.tenant_id == tenant_id).to_list()
    count       = 0

    for user in users:
        user.draft_include     = new_include
        user.draft_cycle_start = new_cycle_start
        if reset_counters:
            user.draft_used = 0
        await user.save()
        count += 1

    logger.info(
        "sync_tenant_users_to_plan: tenant=%s tier=%s term=%s include=%d "
        "reset=%s users=%d",
        tenant_id, new_tier, new_term_unit, new_include, reset_counters, count,
    )
    return count