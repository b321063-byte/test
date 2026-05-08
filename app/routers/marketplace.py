import os
import json
import logging

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Query, HTTPException, Request, Depends, Header, status
from fastapi.responses import JSONResponse

from app.models.subscription import (
    MarketplaceSubscription,
    MarketplaceOperation,
    SubscriptionStatus,
    OperationStatus,
    PlanTier,
    PLAN_ID_TO_TIER,
    PLAN_INCLUDED_DRAFTS,
)
from app.models.user import User
from app.schemas.marketplace import (
    ActivateRequest,
    ActivateResponse,
    WebhookPayload,
    SubscriptionDetailResponse,
)
from app.middlewares.auth import get_current_user, get_current_user_no_sub_check
from app.middlewares.marketplace_auth import verify_webhook_token
from app.utils.request_verifier import verify_internal_request
from app.middlewares.trial_guard import sync_tenant_users_to_plan
from app.models.subscription import get_plan_drafts, TERM_MONTHLY

from dotenv import load_dotenv

load_dotenv()
logger          = logging.getLogger(__name__)
router          = APIRouter(prefix="/marketplace", tags=["Marketplace"])
internal_router = APIRouter(prefix="/internal",    tags=["Internal"])

THIS_REGION     = os.getenv("THIS_REGION", "india")
INTERNAL_SECRET = os.getenv("INTERNAL_SECRET", "")


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_tier(plan_id: str) -> PlanTier:
    tier = PLAN_ID_TO_TIER.get(plan_id)
    if tier is None:
        logger.warning(
            "Unknown plan_id=%r — defaulting to FREE_TRIAL. "
            "Add it to PLAN_ID_TO_TIER if this is a new plan.",
            plan_id,
        )
        return PlanTier.FREE_TRIAL
    return tier


def _to_detail_response(sub: MarketplaceSubscription) -> SubscriptionDetailResponse:
    return SubscriptionDetailResponse(
        subscription_id  = sub.subscription_id,
        offer_id         = sub.offer_id,
        plan_id          = sub.plan_id,
        quantity         = sub.quantity,
        status           = sub.status,
        is_active        = sub.is_active,
        subscriber_email = sub.subscriber_email,
        subscriber_name  = sub.subscriber_name,
        tenant_id        = sub.tenant_id,
        created_at       = sub.created_at,
        activated_at     = sub.activated_at,
    )



# ─────────────────────────────────────────────────────────────────────────────
# HELPER: extract term_unit from raw resolve payload
# Add this function anywhere in the file before activate_subscription
# ─────────────────────────────────────────────────────────────────────────────
 
def _extract_term_unit(raw_payload: dict | None) -> str:
    """
    Pulls term.termUnit from the Microsoft resolve payload.
    Returns "P1M" (monthly) if not found — safe default.
 
    Payload path: raw_resolve_payload.subscription.term.termUnit
    """
    try:
        return (
            raw_payload
            .get("subscription", {})
            .get("term", {})
            .get("termUnit", TERM_MONTHLY)
        ) or TERM_MONTHLY
    except Exception:
        return TERM_MONTHLY
 


@internal_router.post("/receive-subscription", status_code=201)
async def receive_mirrored_subscription(
    request: Request,
    payload: dict,
    _=Depends(verify_internal_request),
):
    """
    Router → Backend: stores a resolved subscription record in this backend's DB.
    """
    sub_id = payload.get("subscription_id")
    if not sub_id:
        raise HTTPException(status_code=400, detail="Missing subscription_id.")

    existing = await MarketplaceSubscription.find_one(
        MarketplaceSubscription.subscription_id == sub_id
    )
    if existing:
        # Idempotent: update the marketplace_token in case it was refreshed
        existing.marketplace_token = payload.get("marketplace_token", existing.marketplace_token)
        existing.last_modified     = datetime.utcnow()
        await existing.save()
        logger.info("receive-subscription: sub=%s already exists — updated token", sub_id)
        return {"status": "already_exists", "subscription_id": sub_id}

    sub = MarketplaceSubscription(
        subscription_id     = sub_id,
        marketplace_token   = payload.get("marketplace_token"),
        offer_id            = payload.get("offer_id", ""),
        plan_id             = payload.get("plan_id", ""),
        quantity            = payload.get("quantity"),
        subscriber_email    = payload.get("subscriber_email"),
        subscriber_name     = payload.get("subscriber_name"),
        tenant_id           = payload.get("tenant_id"),
        purchaser_azure_oid = payload.get("purchaser_azure_oid"),
        status              = SubscriptionStatus.PENDING_FULFILLMENT_START,
        raw_resolve_payload = payload.get("raw_resolve_payload"),
        region              = THIS_REGION,
    )
    await sub.insert()

    logger.info(
        "receive-subscription: sub=%s stored on %s backend",
        sub_id, THIS_REGION,
    )
    return {"status": "created", "subscription_id": sub_id}




@router.post("/activate", response_model=ActivateResponse)
async def activate_subscription(
    request: ActivateRequest,
    current_user=Depends(get_current_user_no_sub_check),
):
    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in again.",
        )
 
    sub = await MarketplaceSubscription.find_one(
        MarketplaceSubscription.subscription_id == request.subscription_id
    )
    if not sub:
        raise HTTPException(
            status_code=404,
            detail=(
                "Subscription record not found on this backend. "
                "The router should have sent it via /internal/receive-subscription."
            ),
        )
 
    if sub.status == SubscriptionStatus.SUBSCRIBED and sub.is_active:
        logger.info("Subscription %s already active", request.subscription_id)
        return ActivateResponse(
            success=True,
            subscription_id=request.subscription_id,
            message="Subscription already active.",
        )
 
    tier      = _resolve_tier(request.plan_id)
    # ── Extract term_unit from the stored resolve payload ─────────────────
    term_unit = _extract_term_unit(sub.raw_resolve_payload)
    included  = get_plan_drafts(tier, term_unit)   # ← uses term_unit, not plan name
 
    # ── Free trial re-purchase block ──────────────────────────────────────
    if tier == PlanTier.FREE_TRIAL:
        previous_trial = await MarketplaceSubscription.find_one(
            MarketplaceSubscription.tenant_id    == current_user["tenant_id"],
            MarketplaceSubscription.plan_tier    == PlanTier.FREE_TRIAL,
            MarketplaceSubscription.subscription_id != request.subscription_id,
        )
        if previous_trial:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code":    "TRIAL_ALREADY_USED",
                    "error_message": "Your organisation has already used the free trial.",
                },
            )
 
    # ── Deactivate any existing active subscriptions for this tenant ──────
    existing_active = await MarketplaceSubscription.find(
        MarketplaceSubscription.tenant_id    == current_user["tenant_id"],
        MarketplaceSubscription.is_active    == True,
        MarketplaceSubscription.subscription_id != request.subscription_id,
    ).to_list()
 
    for old_sub in existing_active:
        old_sub.is_active     = False
        old_sub.last_modified = datetime.utcnow()
        await old_sub.save()
        logger.info(
            "Deactivated old subscription %s (plan=%s) for tenant=%s",
            old_sub.subscription_id, old_sub.plan_tier, current_user["tenant_id"],
        )
 
    # ── Activate ──────────────────────────────────────────────────────────
    now = datetime.utcnow()
 
    sub.status          = SubscriptionStatus.SUBSCRIBED
    sub.is_active       = True
    sub.user_id         = current_user["id"]
    sub.activated_at    = now
    sub.last_modified   = now
    sub.plan_id         = request.plan_id
    sub.plan_tier       = tier
    sub.term_unit       = term_unit         # ← store term_unit
    sub.included_drafts = included
    sub.drafts_used     = 0
    sub.cycle_start     = now
    sub.cycle_month     = now.month
    sub.region          = THIS_REGION
 
    if not sub.tenant_id and current_user.get("tenant_id"):
        sub.tenant_id = current_user["tenant_id"]
 
    await sub.save()
 
    # ── Provision / reset per-user quotas for all users in tenant ─────────
    if sub.tenant_id:
        await sync_tenant_users_to_plan(
            tenant_id       = sub.tenant_id,
            new_tier        = tier,
            new_term_unit   = term_unit,
            new_cycle_start = now,
            reset_counters  = True,
        )
 
    logger.info(
        "Subscription %s activated — user=%s tier=%s term=%s included_per_user=%d",
        request.subscription_id, current_user["id"], tier, term_unit, included,
    )
 
    return ActivateResponse(
        success=True,
        subscription_id=request.subscription_id,
        message="Subscription activated successfully.",
    )

# ─────────────────────────────────────────────────────────────────────────────
# 3. Webhook — Forwarded by the Function App Router
#
# Microsoft sends webhooks to the router. The router verifies the MS JWT,
# deduplicates, and forwards here. This backend processes the lifecycle event
# and returns 200. The router handles the Microsoft ACK.
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/webhook", status_code=status.HTTP_200_OK)
async def marketplace_webhook(
    request: Request,
    _=Depends(verify_internal_request),
):
    """
    Receives forwarded lifecycle events from the Function App Router.

    The router has already:
      1. Verified the Microsoft JWT
      2. Deduplicated the operation
      3. Determined this is the correct backend

    We trust the router via X-Internal-Secret instead of re-verifying
    the Microsoft JWT, which may fail due to timing or config differences.
    """
    
    try:
        raw_body     = await request.body()
        payload_dict = json.loads(raw_body)
        payload      = WebhookPayload(**payload_dict)
    except Exception as exc:
        logger.error("Webhook parse error: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")

    logger.info(
        "Webhook received: action=%s sub=%s op=%s",
        payload.action, payload.subscriptionId, payload.id,
    )

    # Deduplication (router also deduplicates, this is belt-and-suspenders)
    existing_op = await MarketplaceOperation.find_one(
        MarketplaceOperation.operation_id == payload.id
    )
    if existing_op:
        logger.info("Duplicate webhook op %s — skipping", payload.id)
        return {"status": "already_processed"}

    operation = MarketplaceOperation(
        operation_id     = payload.id,
        subscription_id  = payload.subscriptionId,
        action           = payload.action,
        status           = OperationStatus.IN_PROGRESS,
        offered_plan_id  = payload.planId,
        offered_quantity = payload.quantity,
        raw_payload      = payload_dict,
        # dimension_id / effective_start only set if present in payload
        dimension_id     = payload_dict.get("dimension"),
        effective_start  = payload_dict.get("effectiveStartTime"),
    )
    await operation.insert()

    try:
        sub    = await MarketplaceSubscription.find_one(
            MarketplaceSubscription.subscription_id == payload.subscriptionId
        )
        action = payload.action.lower()
        now    = datetime.utcnow()

        if action == "changeplan":
            if sub and payload.planId:
                new_tier      = _resolve_tier(payload.planId)
                # ChangePlan webhook does NOT include term — preserve existing term_unit
                new_term_unit = sub.term_unit
                new_included  = get_plan_drafts(new_tier, new_term_unit)
 
                sub.plan_id         = payload.planId
                sub.plan_tier       = new_tier
                sub.included_drafts = new_included
                sub.drafts_used     = 0
                sub.cycle_start     = now
                sub.cycle_month     = now.month
                sub.last_modified   = now
                await sub.save()
 
                if sub.tenant_id:
                    await sync_tenant_users_to_plan(
                        tenant_id       = sub.tenant_id,
                        new_tier        = new_tier,
                        new_term_unit   = new_term_unit,
                        new_cycle_start = now,
                        reset_counters  = True,
                    )
 
                logger.info(
                    "Plan changed sub=%s → %s term=%s included_per_user=%d",
                    payload.subscriptionId, new_tier, new_term_unit, new_included,
                )

        elif action == "changequantity":
            if sub and payload.quantity is not None:
                sub.quantity      = payload.quantity
                sub.last_modified = now
                await sub.save()

        elif action == "suspend":
            if sub:
                sub.status        = SubscriptionStatus.SUSPENDED
                sub.is_active     = False
                sub.suspended_at  = now
                sub.last_modified = now
                await sub.save()

        elif action == "reinstate":
            if sub:
                sub.status        = SubscriptionStatus.SUBSCRIBED
                sub.is_active     = True
                sub.suspended_at  = None
                sub.last_modified = now
                await sub.save()

        elif action == "unsubscribe":
            if sub:
                sub.status          = SubscriptionStatus.UNSUBSCRIBED
                sub.is_active       = False
                sub.unsubscribed_at = now
                sub.last_modified   = now
                await sub.save()

        elif action == "renew":
            if sub:
                tier = PlanTier(sub.plan_tier)
                sub.drafts_used   = 0
                sub.cycle_start   = now
                sub.cycle_month   = now.month
                sub.last_modified = now
                await sub.save()
 
                if sub.tenant_id:
                    await sync_tenant_users_to_plan(
                        tenant_id       = sub.tenant_id,
                        new_tier        = tier,
                        new_term_unit   = sub.term_unit,
                        new_cycle_start = now,
                        reset_counters  = True,
                    )
 
                logger.info(
                    "Subscription %s renewed (term=%s) — all user counters reset",
                    payload.subscriptionId, sub.term_unit,
                )
        else:
            logger.warning("Unknown webhook action: %s", payload.action)

        operation.status   = OperationStatus.SUCCEEDED
        operation.acked_at = datetime.utcnow()
        await operation.save()

    except Exception as exc:
        logger.error("Webhook processing error for op %s: %s", payload.id, exc)
        operation.status = OperationStatus.FAILED
        await operation.save()

    return {"status": "processed", "operation_id": payload.id}


# ─────────────────────────────────────────────────────────────────────────────
# 4. Subscription detail — authenticated
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/subscription/{subscription_id}",
    response_model=SubscriptionDetailResponse,
)
async def get_subscription(
    subscription_id: str,
    current_user=Depends(get_current_user),
):
    sub = await MarketplaceSubscription.find_one(
        MarketplaceSubscription.subscription_id == subscription_id
    )
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    return _to_detail_response(sub)


# ─────────────────────────────────────────────────────────────────────────────
# 5. My subscription — probe endpoint, NO subscription gate
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/my-subscription", response_model=Optional[SubscriptionDetailResponse])
async def get_my_subscription(
    current_user=Depends(get_current_user_no_sub_check),
):
    """
    Returns the caller's active subscription on THIS backend, or null (HTTP 200).

    Uses get_current_user_no_sub_check so backends that don't own the user
    return null instead of 403. Probed by the Function App Router's
    my-subscription endpoint and by the frontend's detectEnvironment().
    """
    if not current_user:
        return JSONResponse(status_code=200, content=None)

    sub = await MarketplaceSubscription.find_one(
        MarketplaceSubscription.user_id   == current_user["id"],
        MarketplaceSubscription.is_active == True,
    )
    if not sub:
        return JSONResponse(status_code=200, content=None)

    return _to_detail_response(sub)