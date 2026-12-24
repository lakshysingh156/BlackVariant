"""Fixed-window rate limits and concurrency leases backed by Redis.

Both primitives fail closed: if Redis cannot be reached the caller receives
``SecurityStoreUnavailable`` and should refuse the protected action rather than
silently dropping the limit.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from redis.asyncio import Redis


class SecurityStoreUnavailable(Exception):
    """Redis could not evaluate a rate limit or concurrency lease."""


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class RateLimiter(Protocol):
    async def hit(self, *, key: str, limit: int, window_seconds: int) -> RateLimitDecision: ...


_FIXED_WINDOW_LUA = """
local current = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
  ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""


class RedisRateLimiter:
    def __init__(self, client: Redis, *, prefix: str = "bv:rl:") -> None:
        self._client = client
        self._prefix = prefix

    async def hit(self, *, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        try:
            current, ttl = await self._client.eval(
                _FIXED_WINDOW_LUA, 1, f"{self._prefix}{key}", window_seconds
            )
        except Exception as exc:
            raise SecurityStoreUnavailable("Rate limiter store is unavailable.") from exc
        count = int(current)
        ttl_seconds = max(1, int(ttl))
        return RateLimitDecision(
            allowed=count <= limit,
            limit=limit,
            remaining=max(0, limit - count),
            retry_after_seconds=ttl_seconds,
        )


class InMemoryRateLimiter:
    """Single-process limiter used by unit tests and local tooling."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._windows: dict[str, tuple[int, float]] = {}

    async def hit(self, *, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        now = self._clock()
        count, reset_at = self._windows.get(key, (0, now + window_seconds))
        if now >= reset_at:
            count, reset_at = 0, now + window_seconds
        count += 1
        self._windows[key] = (count, reset_at)
        return RateLimitDecision(
            allowed=count <= limit,
            limit=limit,
            remaining=max(0, limit - count),
            retry_after_seconds=max(1, int(reset_at - now + 0.999)),
        )


class ConcurrencyLimiter(Protocol):
    async def acquire(self, *, key: str, limit: int, lease_seconds: int, member: str) -> bool: ...

    async def release(self, *, key: str, member: str) -> None: ...


_ACQUIRE_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
local lease = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - lease)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then
  return 0
end
redis.call('ZADD', KEYS[1], now, ARGV[2])
redis.call('PEXPIRE', KEYS[1], lease * 1000)
return 1
"""


class RedisConcurrencyLimiter:
    def __init__(self, client: Redis, *, prefix: str = "bv:conc:") -> None:
        self._client = client
        self._prefix = prefix

    async def acquire(self, *, key: str, limit: int, lease_seconds: int, member: str) -> bool:
        try:
            result = await self._client.eval(
                _ACQUIRE_LUA, 1, f"{self._prefix}{key}", lease_seconds, member, limit
            )
        except Exception as exc:
            raise SecurityStoreUnavailable("Concurrency limiter store is unavailable.") from exc
        return bool(int(result))

    async def release(self, *, key: str, member: str) -> None:
        try:
            await self._client.zrem(f"{self._prefix}{key}", member)
        except Exception as exc:
            raise SecurityStoreUnavailable("Concurrency limiter store is unavailable.") from exc


class InMemoryConcurrencyLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._leases: dict[str, dict[str, float]] = {}

    async def acquire(self, *, key: str, limit: int, lease_seconds: int, member: str) -> bool:
        now = self._clock()
        active = {
            existing: expires
            for existing, expires in self._leases.get(key, {}).items()
            if expires > now
        }
        self._leases[key] = active
        if member not in active and len(active) >= limit:
            return False
        active[member] = now + lease_seconds
        return True

    async def release(self, *, key: str, member: str) -> None:
        self._leases.get(key, {}).pop(member, None)
