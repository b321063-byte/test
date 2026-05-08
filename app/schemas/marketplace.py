from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
from datetime import datetime
from enum import Enum



# ── Outbound: Marketplace Resolve Response ─────────────────────────────────────

# class SubscriberInfo(BaseModel):
#     emailId: Optional[str] = None
#     objectId: Optional[str] = None
#     tenantId: Optional[str] = None
#     firstName: Optional[str] = None
#     lastName: Optional[str] = None
#     ussecondaryEmails: Optional[List[str]] = None


# class TermUnit(BaseModel):
#     termUnit: Optional[str] = None
#     chargeDuration: Optional[str] = None


# class ResolvedSubscription(BaseModel):
#     id: str
#     subscriptionName: Optional[str] = None
#     offerId: str
#     planId: str
#     quantity: Optional[int] = None
#     subscription: Optional[Dict[str, Any]] = None
#     subscriptionStatus: Optional[str] = None
#     allowedCustomerOperations: Optional[List[str]] = None
#     subscribedCustomerInfo: Optional[SubscriberInfo] = None
#     sessionId: Optional[str] = None
#     sessionMode: Optional[str] = None
#     isFreeTrial: Optional[bool] = None
#     isTest: Optional[bool] = None
#     sandboxType: Optional[str] = None
#     term: Optional[TermUnit] = None


# ── Inbound: Webhook ───────────────────────────────────────────────────────────

class WebhookPayload(BaseModel):
    """
    Payload sent by Microsoft to your registered webhook URL.
    https://learn.microsoft.com/en-us/azure/marketplace/partner-center-portal/pc-saas-fulfillment-webhook
    """
    id: str                          # Operation ID (GUID)
    activityId: Optional[str] = None
    subscriptionId: str
    publisherId: Optional[str] = None
    offerId: Optional[str] = None
    planId: Optional[str] = None
    quantity: Optional[int] = None
    action: str                      # ChangePlan | ChangeQuantity | Suspend | Reinstate | Unsubscribe | Renew
    timeStamp: Optional[str] = None
    status: Optional[str] = None


# ── API Responses ──────────────────────────────────────────────────────────────

class LandingPageResponse(BaseModel):
    subscription_id: str
    offer_id: str
    plan_id: str
    quantity: Optional[int] = None
    subscriber_email: Optional[str] = None
    subscriber_name: Optional[str] = None
    status: str
    is_test: bool = False


class ActivateRequest(BaseModel):
    subscription_id: str
    plan_id: str
    quantity: Optional[int] = None


class ActivateResponse(BaseModel):
    success: bool
    subscription_id: str
    message: str


class SubscriptionDetailResponse(BaseModel):
    subscription_id: str
    offer_id: str
    plan_id: str
    quantity: Optional[int] = None
    status: str
    is_active: bool
    subscriber_email: Optional[str] = None
    subscriber_name: Optional[str] = None
    tenant_id: Optional[str] = None
    created_at: datetime
    activated_at: Optional[datetime] = None


# class OperationAckRequest(BaseModel):
#     """Body sent back to Microsoft to ack a webhook operation."""
#     status: str = "Success"          # Success | Failure
#     planId: Optional[str] = None
#     quantity: Optional[int] = None