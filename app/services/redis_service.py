
import logging
import os
from datetime import datetime
from typing import Optional, List

import redis.asyncio as redis

logger = logging.getLogger(__name__)


class RedisService:
    def __init__(self, redis_url: str = None):
        self.redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._client: Optional[redis.Redis] = None

    # ── Public client property — never returns None ───────────────────────────

    @property
    def client(self) -> redis.Redis:
        if self._client is None:
            raise RuntimeError(
                "Redis client is not initialized. "
                "Ensure redis_service.connect() completed successfully at startup. "
                f"REDIS_URL={self.redis_url!r}"
            )
        return self._client

    @property
    def is_connected(self) -> bool:
        return self._client is not None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        """
        Connect to Redis. Raises on failure so the app startup fails loudly
        instead of running with a None client.

        For Azure private endpoints over VNet, the socket timeouts matter —
        a VNet misconfiguration will hang here rather than in the first request.
        """
        url = self.redis_url
        if not url:
            raise EnvironmentError("REDIS_URL environment variable is not set.")

        logger.info("Connecting to Redis at %s …", url)
        try:
            client = await redis.from_url(
                url,
                encoding="utf-8",
                decode_responses=True,
                max_connections=50,
                socket_connect_timeout=10,   # give VNet/private endpoint time to resolve
                socket_timeout=10,
                retry_on_timeout=True,
            )
            await client.ping()              # fail fast — confirms the socket is live
            self._client = client
            logger.info("Redis connected successfully.")
        except Exception as e:
            self._client = None
            logger.error("Redis connection FAILED: %s", e)
            raise                            # bubble up → startup fails visibly

    async def disconnect(self) -> None:
        if self._client:
            await self._client.close()
            self._client = None
            logger.info("Redis connection closed.")

    # ── Helpers (used outside chat_service) ──────────────────────────────────

    async def get(self, key: str) -> Optional[str]:
        try:
            return await self.client.get(key)
        except Exception as e:
            logger.error("Redis GET %s failed: %s", key, e)
            return None

    async def set(self, key: str, value: str, ex: Optional[int] = None) -> bool:
        try:
            await self.client.set(key, value, ex=ex)
            return True
        except Exception as e:
            logger.error("Redis SET %s failed: %s", key, e)
            return False

    async def delete(self, key: str) -> bool:
        try:
            await self.client.delete(key)
            return True
        except Exception as e:
            logger.error("Redis DELETE %s failed: %s", key, e)
            return False

    async def delete_pattern(self, pattern: str) -> int:
        deleted_count = 0
        try:
            cursor = 0
            while True:
                cursor, keys = await self.client.scan(cursor=cursor, match=pattern, count=100)
                if keys:
                    deleted_count += await self.client.delete(*keys)
                if cursor == 0:
                    break
        except Exception as e:
            logger.error("Redis DELETE pattern %s failed: %s", pattern, e)
        logger.info("Deleted %d keys matching pattern: %s", deleted_count, pattern)
        return deleted_count

    async def exists(self, key: str) -> bool:
        try:
            return await self.client.exists(key) > 0
        except Exception as e:
            logger.error("Redis EXISTS %s failed: %s", key, e)
            return False

    async def scan_keys(self, pattern: str, count: int = 100) -> List[str]:
        all_keys: List[str] = []
        try:
            cursor = 0
            while True:
                cursor, keys = await self.client.scan(cursor=cursor, match=pattern, count=count)
                all_keys.extend(keys)
                if cursor == 0:
                    break
        except Exception as e:
            logger.error("Redis SCAN %s failed: %s", pattern, e)
        return all_keys

    def get_current_timestamp(self) -> str:
        return datetime.utcnow().isoformat()


# Singleton instance
redis_service = RedisService()