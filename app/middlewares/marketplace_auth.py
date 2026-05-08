import logging
import os
from typing import Optional

import jwt
from jwt import PyJWKClient
from fastapi import Request, HTTPException

logger = logging.getLogger(__name__)

PUBLISHER_TENANT_ID = os.getenv("PUBLISHER_TENANT_ID")

# Fixed by Microsoft — audience for marketplace webhook notifications.
MARKETPLACE_NOTIFICATION_AUDIENCE = "28d967f0-9b4f-4f48-84cc-df5c1b6fa191"

JWKS_URL = "https://login.microsoftonline.com/common/discovery/v2.0/keys"

# Module-level singleton — reused across warm invocations.
# Avoids fetching JWKS on every request.
_jwks_client: Optional[PyJWKClient] = None


def _get_jwks_client() -> PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = PyJWKClient(JWKS_URL, cache_keys=True, lifespan=3600)
    return _jwks_client


async def verify_webhook_token(request: Request):
    """
    FastAPI dependency that validates the Bearer JWT on incoming webhook calls.

    Raises:
        HTTP 500 – PUBLISHER_TENANT_ID is not configured.
        HTTP 401 – Token is missing, malformed, expired, or fails validation.
    """
    if not PUBLISHER_TENANT_ID:
        logger.error("PUBLISHER_TENANT_ID is not set — cannot verify webhook tokens.")
        raise HTTPException(
            status_code=500,
            detail="Server misconfiguration: PUBLISHER_TENANT_ID is not set.",
        )

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or malformed Authorization header.",
        )

    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Empty bearer token.")

    try:
        signing_key = _get_jwks_client().get_signing_key_from_jwt(token)

        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=MARKETPLACE_NOTIFICATION_AUDIENCE,
            issuer=f"https://sts.windows.net/{PUBLISHER_TENANT_ID}/",
            options={
                "verify_signature": True,
                "verify_exp": True,
                "verify_aud": True,
                "verify_iss": True,
            },
        )

        logger.debug(
            "Webhook token verified. sub=%s tid=%s",
            payload.get("sub"),
            payload.get("tid"),
        )
        return payload

    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Webhook token has expired.")
    except jwt.InvalidAudienceError:
        raise HTTPException(status_code=401, detail="Webhook token audience mismatch.")
    except jwt.InvalidIssuerError:
        raise HTTPException(status_code=401, detail="Webhook token issuer mismatch.")
    except Exception as exc:
        logger.warning("Webhook token validation failed: %s", exc)
        raise HTTPException(status_code=401, detail=f"Invalid webhook token: {exc}")