from beanie import Document, Indexed
from pydantic import Field
from datetime import datetime
from typing import Optional, Dict, Any
from enum import Enum


class SubscriptionStatus(str, Enum):
    PENDING_FULFILLMENT_START = "PendingFulfillmentStart"
    SUBSCRIBED                = "Subscribed"
    SUSPENDED                 = "Suspended"
    UNSUBSCRIBED              = "Unsubscribed"


class OperationStatus(str, Enum):
    IN_PROGRESS = "InProgress"
    SUCCEEDED   = "Succeeded"
    FAILED      = "Failed"


class PlanTier(str, Enum):
    FREE_TRIAL            = "free_trial"
    LEXQUILL_LITE_INDIA   = "lexquill_lite_india"
    LEXQUILL_LITE_AUS     = "lexquill_lite_aus"
    LEXQUILL_PRO_INDIA    = "lexquill_pro_india"
    LEXQUILL_PRO_AUS      = "lexquill_pro_aus"
    LEXQUILL_ELITE_INDIA  = "lexquill_elite_india"
    LEXQUILL_ELITE_AUS    = "lexquill_elite_aus"


# Maps Azure plan_id string → PlanTier enum
PLAN_ID_TO_TIER: dict[str, PlanTier] = {
    "free_trial_india":      PlanTier.FREE_TRIAL,
    "free_trial_aus":        PlanTier.FREE_TRIAL,
    "lexquill_lite_india":   PlanTier.LEXQUILL_LITE_INDIA,
    "lexquill_lite_aus":     PlanTier.LEXQUILL_LITE_AUS,
    "lexquill_pro_india":    PlanTier.LEXQUILL_PRO_INDIA,
    "lexquill_pro_aus":      PlanTier.LEXQUILL_PRO_AUS,
    "lexquill_elite_india":  PlanTier.LEXQUILL_ELITE_INDIA,
    "lexquill_elite_aus":    PlanTier.LEXQUILL_ELITE_AUS,
}

PLAN_BASE_MONTHLY_DRAFTS: dict[PlanTier, int] = {
    PlanTier.FREE_TRIAL:           10,    # one-time cap, never resets
    PlanTier.LEXQUILL_LITE_INDIA:  30,
    PlanTier.LEXQUILL_LITE_AUS:    30,
    PlanTier.LEXQUILL_PRO_INDIA:   100,
    PlanTier.LEXQUILL_PRO_AUS:     100,
    PlanTier.LEXQUILL_ELITE_INDIA: 250,
    PlanTier.LEXQUILL_ELITE_AUS:   250,
}

PLAN_INCLUDED_DRAFTS: dict[PlanTier, int] = {
    PlanTier.FREE_TRIAL:             10,    # total, never resets
    PlanTier.LEXQUILL_LITE_MONTHLY:  30,    # per month
    PlanTier.LEXQUILL_PRO_MONTHLY:   100,   # per month
    PlanTier.LEXQUILL_ELITE_MONTHLY: 250,   # per month
    PlanTier.LEXQUILL_LITE_YEARLY:   360,   # 30 × 12
    PlanTier.LEXQUILL_PRO_YEARLY:    1200,  # 100 × 12
    PlanTier.LEXQUILL_ELITE_YEARLY:  3000,  # 250 × 12
}


# Term unit constants (from Microsoft Marketplace term.termUnit)
TERM_MONTHLY = "P1M"
TERM_YEARLY  = "P1Y"

def get_plan_drafts(tier: PlanTier, term_unit: Optional[str]) -> int:
    """
    Returns the total drafts included for the current billing cycle.
 
    Free trial  → 10 (always, regardless of term_unit)
    P1M         → base monthly limit
    P1Y         → base monthly limit × 12
    Unknown     → base monthly limit (safe default)
    """
    base = PLAN_BASE_MONTHLY_DRAFTS.get(tier, 10)
    if tier == PlanTier.FREE_TRIAL:
        return base
    if term_unit == TERM_YEARLY:
        return base * 12
    return base   # P1M or any unrecognised term

PLAN_INCLUDED_DRAFTS = PLAN_BASE_MONTHLY_DRAFTS

# Metered dimension
# METERED_DIMENSION_ID = "extra_draft"

# Plan display metadata (used by frontend trial-status endpoint)
 
PLAN_DISPLAY: dict[PlanTier, dict] = {
    PlanTier.FREE_TRIAL: {
        "name": "Free Trial", "region": None,
        "price_inr": 0, "price_aud": 0,
    },
    PlanTier.LEXQUILL_LITE_INDIA: {
        "name": "LexQuill Lite", "region": "india",
        "price_inr_monthly": 699,  "price_inr_yearly": 399,
    },
    PlanTier.LEXQUILL_LITE_AUS: {
        "name": "LexQuill Lite", "region": "australia",
        "price_aud_monthly": 15.99, "price_aud_yearly": 9.99,
    },
    PlanTier.LEXQUILL_PRO_INDIA: {
        "name": "LexQuill Pro", "region": "india",
        "price_inr_monthly": 999,  "price_inr_yearly": 599,
    },
    PlanTier.LEXQUILL_PRO_AUS: {
        "name": "LexQuill Pro", "region": "australia",
        "price_aud_monthly": 24.99, "price_aud_yearly": 14.99,
    },
    PlanTier.LEXQUILL_ELITE_INDIA: {
        "name": "LexQuill Elite", "region": "india",
        "price_inr_monthly": 1499, "price_inr_yearly": 999,
    },
    PlanTier.LEXQUILL_ELITE_AUS: {
        "name": "LexQuill Elite", "region": "australia",
        "price_aud_monthly": 34.99, "price_aud_yearly": 24.99,
    },
}
 
 

 
# ─────────────────────────────────────────────────────────────────────────────
# Documents
# ─────────────────────────────────────────────────────────────────────────────
 
class MarketplaceSubscription(Document):
    # ── Marketplace identifiers ───────────────────────────────────────────────
    subscription_id:     str           = Indexed(unique=True)
    marketplace_token:   Optional[str] = None
    offer_id:            str
    plan_id:             str
    quantity:            Optional[int] = None
 
    # ── Billing term ──────────────────────────────────────────────────────────
    # Extracted from raw_resolve_payload.subscription.term.termUnit
    # "P1M" = monthly   "P1Y" = yearly   None = unknown / free trial
    term_unit: Optional[str] = None     # ← NEW — drives reset cadence
 
    # ── Subscriber info ───────────────────────────────────────────────────────
    subscriber_email:    Optional[str] = None
    subscriber_name:     Optional[str] = None
    tenant_id:           Optional[str] = None
    purchaser_azure_oid: Optional[str] = None
    user_id:             Optional[str] = None
 
    # ── Plan tier ─────────────────────────────────────────────────────────────
    plan_tier:           PlanTier = PlanTier.FREE_TRIAL
    region:              str      = "india"
 
    # ── Draft quota (tenant aggregate — for reporting only) ───────────────────
    # Per-user quotas live on User.draft_used / User.draft_include
    included_drafts:     int              = 10
    drafts_used:         int              = 0
    cycle_start:         Optional[datetime] = None
    cycle_month:         Optional[int]    = None   # 1–12
 
    # ── Status ────────────────────────────────────────────────────────────────
    status:              SubscriptionStatus = SubscriptionStatus.PENDING_FULFILLMENT_START
    is_active:           bool = False
 
    # ── Dates ─────────────────────────────────────────────────────────────────
    created_at:          datetime          = Field(default_factory=datetime.utcnow)
    activated_at:        Optional[datetime] = None
    suspended_at:        Optional[datetime] = None
    unsubscribed_at:     Optional[datetime] = None
    last_modified:       datetime          = Field(default_factory=datetime.utcnow)
 
    raw_resolve_payload: Optional[Dict[str, Any]] = None
 
    class Settings:
        name = "marketplace_subscriptions"
        indexes = [
            [("subscription_id", 1)],
            [("tenant_id", 1), ("is_active", 1)],
            [("user_id",   1), ("is_active", 1)],
            [("subscriber_email", 1)],
            [("status", 1), ("created_at", -1)],
            [("tenant_id", 1), ("plan_tier", 1)],
            [("is_active", 1), ("cycle_month", 1)],
        ]
 
    class Config:
        use_enum_values = True


class MarketplaceOperation(Document):
    operation_id:     str             = Indexed(unique=True)
    subscription_id:  str             = Indexed()
    action:           str
    status:           OperationStatus = OperationStatus.IN_PROGRESS
    offered_plan_id:  Optional[str]   = None
    offered_quantity: Optional[int]   = None
    received_at:      datetime        = Field(default_factory=datetime.utcnow)
    acked_at:         Optional[datetime] = None
    raw_payload:      Optional[Dict[str, Any]] = None
 
    class Settings:
        name = "marketplace_operations"
        indexes = [
            [("subscription_id", 1), ("received_at", -1)],
            [("operation_id", 1)],
        ]
 
    class Config:
        use_enum_values = True

    """Audit log for every usage event sent to Microsoft Metering API."""
    subscription_id: str
    dimension_id:    str
    quantity:        float
    effective_start: datetime
    emitted_at:      datetime          = Field(default_factory=datetime.utcnow)
    ms_response_id:  Optional[str]     = None
    status:          str               = "pending"   # pending|accepted|duplicate|error|expired
    error_detail:    Optional[str]     = None
    tenant_id:       Optional[str]     = None
    user_id:         Optional[str]     = None
    draft_id:        Optional[str]     = None

    class Settings:
        name = "metered_usage_events"
        indexes = [
            [("subscription_id", 1), ("emitted_at", -1)],
            [("status", 1), ("emitted_at", -1)],
        ]