# from __future__ import annotations

# import json
# import logging
# import os
# from datetime import datetime, timezone
# from typing import Any, Dict, List, Optional

# from app.models.chat import ChatHistory
# from app.services.redis_service import redis_service

# logger = logging.getLogger(__name__)

# REDIS_HISTORY_WINDOW: int = int(os.getenv("CHAT_REDIS_HISTORY_WINDOW", "20"))
# REDIS_TTL: int = int(os.getenv("CHAT_REDIS_TTL", str(2 * 60 * 60)))


# def _redis_key(tenant_id: str, user_id: str, draft_id: str) -> str:
#     return f"chat:{tenant_id}:{user_id}:{draft_id}"


# def _now_iso() -> str:
#     return datetime.now(timezone.utc).isoformat()


# class ChatService:

#     # ── History retrieval ─────────────────────────────────────────────────────

#     async def get_history(
#         self,
#         *,
#         tenant_id: str,
#         user_id: str,
#         draft_id: str,
#     ) -> List[Dict[str, Any]]:
#         """
#         Return up to REDIS_HISTORY_WINDOW recent messages.
#         Falls back to Mongo tail on Redis miss (e.g. after restart).
#         """
#         key = _redis_key(tenant_id, user_id, draft_id)
#         raw: List[str] = await redis_service.client.lrange(key, -REDIS_HISTORY_WINDOW, -1)

#         if raw:
#             await redis_service.client.expire(key, REDIS_TTL)
#             return [json.loads(m) for m in raw]

#         # Redis miss → warm from Mongo
#         logger.debug("Redis miss for draft %s – warming from Mongo", draft_id)
#         record = await ChatHistory.find_one(
#             ChatHistory.draft_id == draft_id,
#             ChatHistory.tenant_id == tenant_id,
#         )
#         if not record or not record.messages:
#             return []

#         tail = record.messages[-REDIS_HISTORY_WINDOW:]
#         await self._warm_redis(key, tail)
#         return tail

#     # ── Full history for display ──────────────────────────────────────────────

#     async def get_full_history(
#         self,
#         *,
#         draft_id: str,
#         user_id: str,
#         tenant_id: str,
#     ) -> Optional[ChatHistory]:
#         """Return the full ChatHistory document for a draft."""
#         return await ChatHistory.find_one(
#             ChatHistory.draft_id == draft_id,
#             ChatHistory.user_id == user_id,
#             ChatHistory.tenant_id == tenant_id,
#         )

#     # ── Append a user + assistant turn ───────────────────────────────────────

#     async def append_messages(
#         self,
#         *,
#         tenant_id: str,
#         user_id: str,
#         draft_id: str,
#         user_message: str,
#         assistant_message: str,
#     ) -> None:
#         now = _now_iso()
#         user_entry = {"role": "user", "content": user_message, "timestamp": now}
#         assistant_entry = {"role": "assistant", "content": assistant_message, "timestamp": now}

#         # ── Redis ─────────────────────────────────────────────────────────────
#         key = _redis_key(tenant_id, user_id, draft_id)
#         await redis_service.client.rpush(key, json.dumps(user_entry), json.dumps(assistant_entry))
#         await redis_service.client.expire(key, REDIS_TTL)

#         # ── Mongo (upsert) ────────────────────────────────────────────────────
#         record = await ChatHistory.find_one(
#             ChatHistory.draft_id == draft_id,
#             ChatHistory.tenant_id == tenant_id,
#         )
#         if record:
#             record.messages.append(user_entry)
#             record.messages.append(assistant_entry)
#             record.message_count = len(record.messages)
#             record.last_active = datetime.now(timezone.utc)
#             await record.save()
#         else:
#             # First message for this draft
#             record = ChatHistory(
#                 draft_id=draft_id,
#                 user_id=user_id,
#                 tenant_id=tenant_id,
#                 messages=[user_entry, assistant_entry],
#                 message_count=2,
#             )
#             await record.insert()

#     # ── Clear history for a draft ─────────────────────────────────────────────

#     async def clear_history(
#         self,
#         *,
#         draft_id: str,
#         user_id: str,
#         tenant_id: str,
#     ) -> bool:
#         record = await ChatHistory.find_one(
#             ChatHistory.draft_id == draft_id,
#             ChatHistory.user_id == user_id,
#             ChatHistory.tenant_id == tenant_id,
#         )
#         if not record:
#             return False

#         await record.delete()

#         await redis_service.client.delete(_redis_key(tenant_id, user_id, draft_id))
#         logger.info("Cleared chat history for draft %s", draft_id)
#         return True

#     # ── Internal ──────────────────────────────────────────────────────────────

#     async def _warm_redis(self, key: str, messages: List[Dict[str, Any]]) -> None:
#         if messages:
#             await redis_service.client.rpush(key, *[json.dumps(m) for m in messages])
#             await redis_service.client.expire(key, REDIS_TTL)


# chat_service = ChatService()









from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.models.chat import ChatHistory
from app.services.redis_service import redis_service

logger = logging.getLogger(__name__)

REDIS_HISTORY_WINDOW: int = int(os.getenv("CHAT_REDIS_HISTORY_WINDOW", "20"))
REDIS_TTL: int = int(os.getenv("CHAT_REDIS_TTL", str(2 * 60 * 60)))


def _redis_key(tenant_id: str, user_id: str, draft_id: str) -> str:
    return f"chat:{tenant_id}:{user_id}:{draft_id}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ChatService:

    # ── History retrieval ─────────────────────────────────────────────────────

    async def get_history(
        self,
        *,
        tenant_id: str,
        user_id: str,
        draft_id: str,
    ) -> List[Dict[str, Any]]:
        key = _redis_key(tenant_id, user_id, draft_id)

        try:
            raw: List[str] = await redis_service.client.lrange(key, -REDIS_HISTORY_WINDOW, -1)
            if raw:
                await redis_service.client.expire(key, REDIS_TTL)
                return [json.loads(m) for m in raw]
        except RuntimeError:
            # Redis not initialized — degrade gracefully to Mongo only
            logger.warning("Redis unavailable in get_history, falling back to Mongo.")
        except Exception as e:
            # Transient Redis error (network blip, timeout, etc.)
            logger.warning("Redis error in get_history for draft %s: %s", draft_id, e)

        # Redis miss or unavailable → warm from Mongo
        logger.debug("Fetching history from Mongo for draft %s", draft_id)
        record = await ChatHistory.find_one(
            ChatHistory.draft_id == draft_id,
            ChatHistory.tenant_id == tenant_id,
        )
        if not record or not record.messages:
            return []

        tail = record.messages[-REDIS_HISTORY_WINDOW:]
        await self._warm_redis(key, tail)   # best-effort, won't raise
        return tail

    # ── Full history for display ──────────────────────────────────────────────

    async def get_full_history(
        self,
        *,
        draft_id: str,
        user_id: str,
        tenant_id: str,
    ) -> Optional[ChatHistory]:
        return await ChatHistory.find_one(
            ChatHistory.draft_id == draft_id,
            ChatHistory.user_id == user_id,
            ChatHistory.tenant_id == tenant_id,
        )

    # ── Append a user + assistant turn ───────────────────────────────────────

    async def append_messages(
        self,
        *,
        tenant_id: str,
        user_id: str,
        draft_id: str,
        user_message: str,
        assistant_message: str,
    ) -> None:
        now = _now_iso()
        user_entry = {"role": "user", "content": user_message, "timestamp": now}
        assistant_entry = {"role": "assistant", "content": assistant_message, "timestamp": now}

        # ── Redis (best-effort — Mongo is the source of truth) ────────────────
        key = _redis_key(tenant_id, user_id, draft_id)
        try:
            await redis_service.client.rpush(key, json.dumps(user_entry), json.dumps(assistant_entry))
            await redis_service.client.expire(key, REDIS_TTL)
        except RuntimeError:
            logger.warning("Redis unavailable in append_messages, skipping cache write.")
        except Exception as e:
            logger.warning("Redis error in append_messages for draft %s: %s", draft_id, e)

        # ── Mongo upsert (always runs) ────────────────────────────────────────
        record = await ChatHistory.find_one(
            ChatHistory.draft_id == draft_id,
            ChatHistory.tenant_id == tenant_id,
        )
        if record:
            record.messages.append(user_entry)
            record.messages.append(assistant_entry)
            record.message_count = len(record.messages)
            record.last_active = datetime.now(timezone.utc)
            await record.save()
        else:
            await ChatHistory(
                draft_id=draft_id,
                user_id=user_id,
                tenant_id=tenant_id,
                messages=[user_entry, assistant_entry],
                message_count=2,
            ).insert()

    # ── Clear history for a draft ─────────────────────────────────────────────

    async def clear_history(
        self,
        *,
        draft_id: str,
        user_id: str,
        tenant_id: str,
    ) -> bool:
        record = await ChatHistory.find_one(
            ChatHistory.draft_id == draft_id,
            ChatHistory.user_id == user_id,
            ChatHistory.tenant_id == tenant_id,
        )
        if not record:
            return False

        await record.delete()

        try:
            await redis_service.client.delete(_redis_key(tenant_id, user_id, draft_id))
        except Exception as e:
            logger.warning("Redis error in clear_history for draft %s: %s", draft_id, e)

        logger.info("Cleared chat history for draft %s", draft_id)
        return True

    # ── Internal ──────────────────────────────────────────────────────────────

    async def _warm_redis(self, key: str, messages: List[Dict[str, Any]]) -> None:
        """Best-effort Redis warm — never raises, Mongo is the source of truth."""
        if not messages:
            return
        try:
            await redis_service.client.rpush(key, *[json.dumps(m) for m in messages])
            await redis_service.client.expire(key, REDIS_TTL)
        except Exception as e:
            logger.warning("Redis warm failed for key %s: %s", key, e)


chat_service = ChatService()