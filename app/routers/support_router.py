"""
app/routers/support_router.py
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Public endpoint — no JWT required so unauthenticated visitors can submit queries.
Optionally attaches the azure_oid when a valid token IS present.
"""

import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, field_validator

from app.models.support_ticket import SupportTicket
from app.services.email_service import (
    send_support_acknowledgement,
    send_support_notification,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/support", tags=["Support"])


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

class SupportTicketRequest(BaseModel):
    name: str
    email: EmailStr
    subject: str
    message: str

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        if len(v) > 120:
            raise ValueError("Name must be 120 characters or fewer.")
        return v

    @field_validator("subject")
    @classmethod
    def subject_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Subject cannot be blank.")
        if len(v) > 200:
            raise ValueError("Subject must be 200 characters or fewer.")
        return v

    @field_validator("message")
    @classmethod
    def message_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Message cannot be blank.")
        if len(v) > 5000:
            raise ValueError("Message must be 5,000 characters or fewer.")
        return v


class SupportTicketResponse(BaseModel):
    ticket_id: str
    message: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _try_get_azure_oid(request: Request) -> Optional[str]:
    """
    Best-effort — decode the JWT without verification to grab the oid claim.
    Used only for convenience tagging; never trusted for auth decisions.
    """
    try:
        import jwt as pyjwt

        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth[7:].strip()
        payload = pyjwt.decode(token, options={"verify_signature": False})
        return payload.get("oid")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.post(
    "/submit",
    response_model=SupportTicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a support query",
    description=(
        "Public endpoint. Saves the ticket to MongoDB and sends two emails: "
        "a notification to the support inbox and a thank-you acknowledgement "
        "to the submitter."
    ),
)
async def submit_support_ticket(
    body: SupportTicketRequest,
    request: Request,
) -> SupportTicketResponse:
    azure_oid = _try_get_azure_oid(request)

    # ── 1. Persist ticket ──────────────────────────────────────────────────
    try:
        ticket = SupportTicket(
            name            = body.name,
            email           = body.email,
            subject         = body.subject,
            message         = body.message,
            user_azure_oid  = azure_oid,
            created_at      = datetime.utcnow(),
        )
        await ticket.insert()
        ticket_id = str(ticket.id)
        logger.info(
            "Support ticket created: %s | %s | %s",
            ticket_id, body.email, body.subject,
        )
    except Exception as exc:
        logger.error("Failed to save support ticket: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save your query. Please try again or email us directly.",
        )

    # ── 2. Fire emails (non-blocking — failures logged, not surfaced) ──────
    await send_support_notification(
        ticket_id = ticket_id,
        name      = body.name,
        email     = body.email,
        subject   = body.subject,
        message   = body.message,
    )
    await send_support_acknowledgement(
        name      = body.name,
        email     = body.email,
        subject   = body.subject,
        ticket_id = ticket_id,
    )

    return SupportTicketResponse(
        ticket_id = ticket_id,
        message   = (
            "Your query has been received. We'll get back to you "
            "within 2 working days."
        ),
    )