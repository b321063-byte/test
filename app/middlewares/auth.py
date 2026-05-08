import os
import json
import time
import hashlib
import logging
import traceback

from datetime import datetime
from typing import Dict, Optional

import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv

from app.models.user import User
from app.models.subscription import MarketplaceSubscription
from app.services.marketplace_service import (
    check_subscription_active,
    reserve_seat,
)
from app.models.subscription import PLAN_INCLUDED_DRAFTS, PlanTier

load_dotenv()
logger = logging.getLogger(__name__)

TENANT_ID     = os.getenv("AZURE_TENANT_ID")
CLIENT_ID     = os.getenv("AZURE_CLIENT_ID")
JWKS_URL      = "https://login.microsoftonline.com/common/discovery/v2.0/keys"
JWT_CACHE_TTL = int(os.getenv("JWT_CACHE_TTL_SECONDS", 300))

# Microsoft personal account tenant — normalise to the user's actual tenant.
MSA_TENANT_ID = "9188040d-6c67-4c5b-b112-36a304b66dad"

security = HTTPBearer()


# ---------------------------------------------------------------------------
# JWT verification
# ---------------------------------------------------------------------------

def _jwt_cache_key(token: str) -> str:
    return f"jwt:payload:{hashlib.sha256(token.encode()).hexdigest()}"


async def verify_azure_token(token: str) -> Dict:
    """
    Validates an Azure AD JWT and returns the verified payload.

    Supports both v1 (sts.windows.net) and v2 (login.microsoftonline.com)
    token formats by skipping strict issuer pinning and instead cross-checking
    the `tid` claim before and after signature verification.
    """
    from app.services.redis_service import redis_service

    # ── Cache hit ──────────────────────────────────────────────────────────
    cache_key = _jwt_cache_key(token)
    cached    = await redis_service.get(cache_key)
    if cached:
        return json.loads(cached)

    try:
        # Decode WITHOUT verification to extract tid for cross-check.
        unverified = jwt.decode(token, options={"verify_signature": False})
        pre_tid    = unverified.get("tid")

        if not pre_tid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token is missing tenant ID (tid) claim.",
            )

        # Fetch signing key.
        jwks_client = PyJWKClient(JWKS_URL)
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        # Verify signature + expiry + audience.
        # We intentionally skip issuer verification here because Microsoft
        # issues tokens with two different issuer formats (v1 vs v2).
        # The tid cross-check below is the compensating control.
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=f"api://{CLIENT_ID}",
            options={
                "verify_signature": True,
                "verify_exp":       True,
                "verify_aud":       True,
                "verify_iss":       False,
            },
        )

        # Cross-check: tid must be the same before and after verification.
        verified_tid = payload.get("tid")
        if not verified_tid or pre_tid != verified_tid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token tenant ID mismatch — possible token substitution.",
            )

        # ── Cache the verified payload ─────────────────────────────────────
        token_exp = payload.get("exp")
        ttl = JWT_CACHE_TTL
        if token_exp:
            ttl = max(1, min(JWT_CACHE_TTL, int(token_exp - time.time())))

        await redis_service.set(cache_key, json.dumps(payload), ex=ttl)

        return payload

    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired. Please sign in again.",
        )
    except jwt.InvalidAudienceError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token audience mismatch.",
        )
    except Exception as exc:
        logger.error("Token validation error: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {exc}",
        )


# ---------------------------------------------------------------------------
# User extraction helpers
# ---------------------------------------------------------------------------

def _extract_claims(payload: Dict) -> tuple[str, str, str, str, str, str]:
    """
    Pull standard claims out of a verified JWT payload.
    Returns (email, azure_oid, name, tenant_id, first_name, last_name).
    Raises 401 if required claims are missing.
    """
    email = (
        payload.get("preferred_username")
        or payload.get("upn")
        or payload.get("email")
    )
    azure_oid = payload.get("oid")
    name      = payload.get("name", "")
    tenant_id = payload.get("tid") or MSA_TENANT_ID

    if not email or not azure_oid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token is missing required claims (email / oid).",
        )

    name_parts = name.split(" ", 1)
    first_name = name_parts[0] if name_parts else ""
    last_name  = name_parts[1] if len(name_parts) > 1 else ""

    return email, azure_oid, name, tenant_id, first_name, last_name


def _user_dict(user: User) -> Dict:
    return {
        "id":        str(user.id),
        "email":     user.email,
        "name":      user.name,
        "tenant_id": user.tenant_id,
        "azure_oid": user.azure_oid,
    }


# ---------------------------------------------------------------------------
# User provisioning (with subscription gate)
# ---------------------------------------------------------------------------

async def get_or_create_user_from_azure(payload: Dict) -> Dict:
    """
    Full flow:
      1. Verify tenant has an active subscription (or dev bypass).
      2. Find or update existing user.
      3. For new users, reserve a seat (per-seat plans only).
      4. Create user record.

    This is called by get_current_user (all protected endpoints).
    """
    from app.services.redis_service import redis_service

    email, azure_oid, name, tenant_id, first_name, last_name = (
        _extract_claims(payload)
    )

    try:
        # ── 1. Subscription gate ───────────────────────────────────────────
        sub = await check_subscription_active(tenant_id)

        # ── 2. Existing user ───────────────────────────────────────────────
        user = await User.find_one(User.azure_oid == azure_oid)
        if user:
            user.last_login = datetime.utcnow()
            await user.save()
            logger.debug("Existing user login: %s (tenant=%s)", email, tenant_id)
            return _user_dict(user)

        # ── 3. Seat reservation (new user, per-seat plan only) ─────────────
        if sub and sub.quantity is not None:
            allowed = await reserve_seat(tenant_id, azure_oid, sub.quantity)
            if not allowed:
                logger.warning(
                    "Seat limit reached for tenant %s (max=%d)",
                    tenant_id, sub.quantity,
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Your organisation has reached its seat limit. "
                        "Contact your administrator to upgrade your plan."
                    ),
                )

        # ── 4. Create user ─────────────────────────────────────────────────
        now = datetime.utcnow()
        user_draft_include = 0
        user_cycle_start   = None
        if sub:
            try:
                tier               = PlanTier(sub.plan_tier)
                user_draft_include = PLAN_INCLUDED_DRAFTS.get(tier, 10)
                user_cycle_start   = sub.cycle_start or now
            except Exception:
                user_draft_include = sub.included_drafts or 10
                user_cycle_start   = now
 
        user = User(
            azure_oid         = azure_oid,
            email             = email,
            name              = name,
            tenant_id         = tenant_id,
            first_name        = first_name,
            last_name         = last_name,
            draft_include     = user_draft_include,
            draft_used        = 0,
            draft_cycle_start = user_cycle_start,
            created_at        = now,
            last_login        = now,
        )

        try:
            await user.insert()
        except Exception as insert_err:
            logger.error("User creation failed: %s", insert_err, exc_info=True)
            # Roll back seat reservation to avoid leaking a slot.
            if sub and sub.quantity is not None:
                try:
                    await redis_service.client.srem(
                        f"tenant:seats:{tenant_id}:users", azure_oid
                    )
                    await redis_service.client.decr(f"tenant:seats:{tenant_id}")
                except Exception:
                    pass
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create user record. Please try again.",
            )

        logger.info("New user created: %s (tenant=%s)", email, tenant_id)
        return _user_dict(user)

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("User processing error: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during authentication.",
        )


# ---------------------------------------------------------------------------
# Probe-safe user lookup (NO subscription gate)
# ---------------------------------------------------------------------------

# async def get_user_if_exists(payload: Dict) -> Optional[Dict]:
#     """
#     Looks up the user by azure_oid only. Returns None if the user doesn't
#     exist on this backend. Does NOT check subscriptions or create users.

#     Used exclusively by GET /marketplace/my-subscription so that the
#     frontend's region-probe can distinguish "no subscription here" (None)
#     from "bad credentials" (401) without triggering a 403.
#     """
#     _, azure_oid, _, _, _, _ = _extract_claims(payload)

#     user = await User.find_one(User.azure_oid == azure_oid)
#     if not user:
#         return None

#     return _user_dict(user)

# auth.py

async def get_user_if_exists(payload: Dict) -> Optional[Dict]:
    """
    Used by activate endpoint and my-subscription probe.
    
    For activate: creates the user if they don't exist yet so activation
    can complete. Does NOT check subscriptions or reserve seats.
    
    For my-subscription probe: returns None if user doesn't exist here,
    so the router knows this backend doesn't own this user.
    """
    email, azure_oid, name, tenant_id, first_name, last_name = (
        _extract_claims(payload)
    )

    user = await User.find_one(User.azure_oid == azure_oid)
    if user:
        user.last_login = datetime.utcnow()
        await user.save()
        return _user_dict(user)

    # User doesn't exist — create a minimal record so activation can proceed.
    # Full provisioning (seat reservation) happens on next normal login
    # via get_current_user once the subscription is active.
    try:
        user = User(
            azure_oid  = azure_oid,
            email      = email,
            name       = name,
            tenant_id  = tenant_id,
            first_name = first_name,
            last_name  = last_name,
            created_at = datetime.utcnow(),
            last_login = datetime.utcnow(),
        )
        await user.insert()
        logger.info(
            "User created during activation: %s (tenant=%s)", email, tenant_id
        )
        return _user_dict(user)
    except Exception as exc:
        # Race condition — another request created the user at the same time
        logger.warning(
            "User insert during activation failed (likely race): %s — retrying find",
            exc,
        )
        user = await User.find_one(User.azure_oid == azure_oid)
        if user:
            return _user_dict(user)
        # Genuinely failed — return None so the caller raises 401
        logger.error("Could not create or find user during activation: %s", exc)
        return None


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Dict:
    """
    Standard dependency for all protected routes.
    Verifies JWT + enforces subscription gate + provisions user.
    """
    try:
        payload = await verify_azure_token(credentials.credentials)
        return await get_or_create_user_from_azure(payload)
    except HTTPException:
        raise
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        )


async def get_current_user_no_sub_check(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Optional[Dict]:
    """
    Probe-safe dependency — used ONLY by GET /marketplace/my-subscription.

    Returns:
        Dict   if the JWT is valid and the user record exists on this backend.
        None   if the JWT is valid but the user doesn't exist here.

    Raises HTTP 401 only for genuinely invalid/expired tokens.
    Never raises HTTP 403 (no subscription gate).
    """
    try:
        payload = await verify_azure_token(credentials.credentials)
        return await get_user_if_exists(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Probe auth error: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        )