import json
import logging
from typing import Any, Protocol

from cachetools import TTLCache
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import Settings

logger = logging.getLogger(__name__)


class CacheBackend(Protocol):
    backend_name: str

    async def get(self, key: str) -> dict[str, Any] | None: ...
    async def set(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None: ...
    async def delete(self, key: str) -> None: ...
    async def ping(self) -> bool: ...
    async def close(self) -> None: ...


class InMemoryCache:
    backend_name = "memory"

    def __init__(self, maxsize: int = 2048, default_ttl: int = 300) -> None:
        self._cache: TTLCache[str, str] = TTLCache(maxsize=maxsize, ttl=default_ttl)

    async def get(self, key: str) -> dict[str, Any] | None:
        raw = self._cache.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    async def set(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None:
        del ttl_seconds  # TTLCache uses a uniform TTL configured at initialization
        self._cache[key] = json.dumps(value)

    async def delete(self, key: str) -> None:
        self._cache.pop(key, None)

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        self._cache.clear()


class RedisCache:
    backend_name = "redis"

    def __init__(self, redis_url: str) -> None:
        self._client = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    async def get(self, key: str) -> dict[str, Any] | None:
        try:
            raw = await self._client.get(key)
        except RedisError:
            logger.warning("Redis GET failed for key %s; falling back to DB", key, exc_info=True)
            return None
        if raw is None:
            return None
        return json.loads(raw)

    async def set(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None:
        try:
            await self._client.set(key, json.dumps(value), ex=ttl_seconds)
        except RedisError:
            logger.warning("Redis SET failed for key %s", key, exc_info=True)

    async def delete(self, key: str) -> None:
        try:
            await self._client.delete(key)
        except RedisError:
            logger.warning("Redis DELETE failed for key %s", key, exc_info=True)

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except RedisError:
            return False

    async def close(self) -> None:
        await self._client.aclose()


def build_cache(settings: Settings) -> CacheBackend:
    if settings.redis_url:
        return RedisCache(settings.redis_url)
    return InMemoryCache(
        maxsize=settings.cache_max_size,
        default_ttl=settings.cache_ttl_seconds,
    )
