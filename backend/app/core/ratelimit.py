"""Fixed-window rate limits per principal and per IP (API spec, Conventions).

Redis when REDIS_URL is set; otherwise an in-process counter, which is allowed only in
development (settings refuse to start elsewhere without Redis).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Protocol

from redis.asyncio import Redis

LIMITS: dict[str, tuple[int, int]] = {
    # bucket: (requests, window seconds)
    "auth_ip": (10, 60),
    # Session refresh per IP (D92): every page load refreshes, and a hotel's staff share one
    # public address. A refresh token is a long random secret, so this guards load, not guessing.
    "auth_refresh_ip": (120, 60),
    "staff": (600, 60),
    "device": (120, 60),
    # Failed pairing codes per IP: 5 in 15 minutes locks pairing from that IP (security spec).
    "pair_fail": (5, 900),
    "staff_code_fail": (10, 900),  # wrong Hotel ID or staff code at code sign-in (D82)
    "site_lead": (5, 3600),  # website demo and contact requests per address (D83)
    "customer_auth_ip": (20, 60),  # traveller sign-up, sign-in, codes (D106)
    "customer_code_fail": (10, 900),  # wrong verification or reset codes per address
    "marketplace_ip": (240, 60),  # public search and property pages per address
    "customer": (600, 60),
    "online_payment": (20, 900),  # checkouts a traveller may open (D121)
    "phone_code": (10, 900),  # codes from room tablets a traveller may try (D118)
}


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    limit: int
    remaining: int
    reset_s: int


class RateLimiter(Protocol):
    async def hit(self, bucket: str, key: str) -> RateDecision: ...
    async def peek(self, bucket: str, key: str) -> int: ...
    async def reset(self) -> None: ...


class MemoryRateLimiter:
    def __init__(self) -> None:
        self._counts: dict[tuple[str, str, int], int] = {}
        self._lock = asyncio.Lock()

    async def hit(self, bucket: str, key: str) -> RateDecision:
        limit, window = LIMITS[bucket]
        now = time.time()
        slot = int(now // window)
        async with self._lock:
            k = (bucket, key, slot)
            self._counts[k] = self._counts.get(k, 0) + 1
            count = self._counts[k]
            if len(self._counts) > 50_000:  # drop old windows
                self._counts = {kk: v for kk, v in self._counts.items() if kk[2] >= slot - 1}
        reset = int((slot + 1) * window - now) + 1
        return RateDecision(count <= limit, limit, max(0, limit - count), reset)

    async def peek(self, bucket: str, key: str) -> int:
        """Current count in this window, without counting a hit."""
        _, window = LIMITS[bucket]
        async with self._lock:
            return self._counts.get((bucket, key, int(time.time() // window)), 0)

    async def reset(self) -> None:
        async with self._lock:
            self._counts.clear()


class RedisRateLimiter:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(url)

    async def hit(self, bucket: str, key: str) -> RateDecision:
        limit, window = LIMITS[bucket]
        now = time.time()
        slot = int(now // window)
        redis_key = f"rl:{bucket}:{key}:{slot}"
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(redis_key)
            pipe.expire(redis_key, window + 5)
            count, _ = await pipe.execute()
        reset = int((slot + 1) * window - now) + 1
        return RateDecision(int(count) <= limit, limit, max(0, limit - int(count)), reset)

    async def peek(self, bucket: str, key: str) -> int:
        _, window = LIMITS[bucket]
        value = await self._redis.get(f"rl:{bucket}:{key}:{int(time.time() // window)}")
        return int(value or 0)

    async def reset(self) -> None:  # used by tests only
        await self._redis.flushdb()


def build_rate_limiter(redis_url: str | None) -> RateLimiter:
    return RedisRateLimiter(redis_url) if redis_url else MemoryRateLimiter()
