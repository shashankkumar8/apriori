"""
Apriori Redis 7 Fabric: Versioned Plan Cache, Single-Flight Stampede Lock (Lua), & SSE Pub/Sub.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import uuid
from typing import Any

import redis

LUA_SAFE_UNLOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


def get_redis_client() -> redis.Redis[Any]:
    url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    return redis.Redis.from_url(
        url, decode_responses=True, socket_connect_timeout=2, socket_timeout=3
    )


def make_plan_cache_key(
    corpus_ver: str,
    model_sha: str,
    pricing_regime: str,
    constraints_dict: dict[str, Any],
) -> str:
    payload = json.dumps(constraints_dict, sort_keys=True, separators=(",", ":")).encode()
    c_hash = hashlib.sha256(payload).hexdigest()[:20]
    return f"plan:{corpus_ver}:{model_sha[:10]}:{pricing_regime}:{c_hash}"


class DistributedLock:
    """Redis SET NX PX lease lock with atomic Lua compare-and-delete."""

    def __init__(self, r_client: redis.Redis[Any], key: str, ttl_ms: int = 5000) -> None:
        self.redis = r_client
        self.key = key
        self.ttl_ms = ttl_ms
        self.token = uuid.uuid4().hex
        self.acquired = False

    def acquire(self) -> bool:
        try:
            self.acquired = bool(self.redis.set(self.key, self.token, nx=True, px=self.ttl_ms))
        except Exception:
            self.acquired = False
        return self.acquired

    def release(self) -> None:
        if not self.acquired:
            return
        with contextlib.suppress(Exception):
            self.redis.eval(LUA_SAFE_UNLOCK, 1, self.key, self.token)
        self.acquired = False


class SingleFlightPlanCache:
    """Coalesces concurrent identical requests per replica via asyncio.Future + Redis cache."""

    def __init__(self, r_client: redis.Redis[Any], ttl_sec: int = 600) -> None:
        self.redis = r_client
        self.ttl_sec = ttl_sec
        self._inflight: dict[str, asyncio.Future[dict[str, Any]]] = {}

    async def get_or_compute(
        self,
        cache_key: str,
        bypass: bool,
        compute_fn: Any,
    ) -> tuple[dict[str, Any], bool]:
        if not bypass:
            try:
                cached = self.redis.get(cache_key)
                if cached:
                    return json.loads(cached), True
            except Exception:
                pass

        if not bypass and cache_key in self._inflight:
            res = await self._inflight[cache_key]
            return res, True

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._inflight[cache_key] = fut

        lock = DistributedLock(self.redis, f"lock:{cache_key}", ttl_ms=5000)
        lock.acquire()
        try:
            result = await asyncio.to_thread(compute_fn)
            if not bypass:
                with contextlib.suppress(Exception):
                    self.redis.setex(cache_key, self.ttl_sec, json.dumps(result))
            if not fut.done():
                fut.set_result(result)
            return result, False
        except Exception as exc:
            if not fut.done():
                fut.set_exception(exc)
            raise
        finally:
            lock.release()
            self._inflight.pop(cache_key, None)


def publish_trace_event(
    r_client: redis.Redis[Any], request_id: str, stage: str, ms: float, detail: str = ""
) -> None:
    """Publishes pipeline timing telemetry to Redis Pub/Sub for cross-replica SSE streaming."""
    event = {"request_id": request_id, "stage": stage, "ms": round(ms, 2), "detail": detail}
    try:
        r_client.publish(f"apriori:trace:{request_id}", json.dumps(event))
        list_key = f"apriori:trace_log:{request_id}"
        pipe = r_client.pipeline()
        pipe.rpush(list_key, json.dumps(event))
        pipe.expire(list_key, 120)
        pipe.execute()
    except Exception:
        pass
