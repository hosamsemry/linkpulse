import logging
import math
import time
from typing import Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import Settings

logger = logging.getLogger(__name__)


class RateLimiter(Protocol):
    async def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ...

    async def close(self) -> None: ...


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, tuple[int, float]] = {}

    async def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        count, reset_at = self._buckets.get(key, (0, 0.0))

        if now >= reset_at:
            self._buckets[key] = (1, now + window_seconds)
            if len(self._buckets) > 10_000:
                self._buckets = {k: v for k, v in self._buckets.items() if v[1] > now}
            return True, 0

        if count >= limit:
            retry_after = max(1, math.ceil(reset_at - now))
            return False, retry_after

        self._buckets[key] = (count + 1, reset_at)
        return True, 0

    async def close(self) -> None:
        self._buckets.clear()


class RedisRateLimiter:
    def __init__(self, redis_url: str) -> None:
        self._client = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    async def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        redis_key = f"rl:{key}"
        try:
            count = await self._client.incr(redis_key)
            if count == 1:
                await self._client.expire(redis_key, window_seconds)
                ttl = window_seconds
            else:
                ttl = await self._client.ttl(redis_key)
                if ttl < 0:
                    await self._client.expire(redis_key, window_seconds)
                    ttl = window_seconds

            if count > limit:
                return False, max(1, int(ttl))
            return True, 0
        except RedisError:
            # Fail open on transient Redis errors so rate-limiter outages don't block traffic
            logger.warning("Redis rate limiter error for key %s; failing open", key, exc_info=True)
            return True, 0

    async def close(self) -> None:
        await self._client.aclose()


def build_rate_limiter(settings: Settings) -> RateLimiter:
    if settings.redis_url:
        return RedisRateLimiter(settings.redis_url)
    return InMemoryRateLimiter()
