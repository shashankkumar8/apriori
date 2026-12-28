"""
Apriori Production Resilience Layer — Uber Cinnamon & Zomato Bulkhead / Kill-Switch Patterns.

Implements three concrete, zero-extra-container distributed-systems safeguards:
  1. Resource Bulkheads (Zomato NYE failure-isolation pattern):
     Dedicated bounded concurrency pools separating:
       - `approval_cp` (P0 money commits — never starved by heavy MILP solves)
       - `milp_cpu`    (P1 HiGHS optimization solves — bounded to prevent CPU thrash)
       - `llm_io`      (P2 external Gemini calls — bounded so slow LLM never exhausts workers)
  2. Priority-Aware Adaptive Concurrency Limiter (Uber Cinnamon / Little's Law pattern):
     Aggregates per-interval p90 latency with EWMA smoothing (preventing stale overload tail
     stickiness), applies AIMD tuning (additive increase when healthy, multiplicative decrease
     under overload), and sheds `P2` analytics -> `P1` plan solves while protecting `P0`
     financial approvals and `/healthz`.
  3. Runtime Feature Flags & Kill Switches (with safe local defaults if Redis is unreachable):
     Enables instant zero-deploy containment (`llm_narration`, `pareto_frontier`, `overlap_penalty`,
     `approvals_enabled`, `maintenance_read_only`) via `x-admin-token`.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import Any, Literal

Priority = Literal["P0", "P1", "P2"]

ROUTE_PRIORITIES: tuple[tuple[str, Priority], ...] = (
    ("/healthz", "P0"),
    ("/ready", "P0"),
    ("/readyz", "P0"),
    ("/api/plan/approve", "P0"),
    ("/api/plan/undo", "P0"),
    ("/api/plan/stress-test", "P2"),
    ("/api/plan/reveal-outcomes", "P2"),
    ("/api/plan/reoptimize", "P1"),
    ("/api/plan/counterfactual", "P1"),
    ("/api/plan", "P1"),
    ("/api/trust/", "P2"),
    ("/api/eval-report", "P2"),
)

DEFAULT_FLAGS: dict[str, bool] = {
    "llm_narration": True,
    "llm_brief_parser": True,
    "pareto_frontier": True,
    "overlap_penalty": True,
    "approvals_enabled": True,
    "maintenance_read_only": False,
}


def classify_route_priority(path: str) -> Priority:
    """Maps an HTTP path to P0 (critical/money), P1 (core solve), or P2 (analytics/shed first)."""
    for prefix, prio in ROUTE_PRIORITIES:
        if path.startswith(prefix):
            return prio
    return "P2"


class BulkheadRejectedError(RuntimeError):
    """Raised when a bulkhead semaphore is saturated (HTTP 503 Retry-After)."""

    def __init__(self, pool_name: str, capacity: int) -> None:
        super().__init__(f"Bulkhead '{pool_name}' saturated (max_concurrent={capacity}).")
        self.pool_name = pool_name
        self.capacity = capacity


class BulkheadPool:
    """Bounded-wait semaphore isolating CPU, DB-approval, and LLM I/O lanes."""

    def __init__(self, name: str, max_concurrent: int, acquire_timeout_sec: float = 0.05) -> None:
        self.name = name
        self.max_concurrent = max(1, int(max_concurrent))
        self.acquire_timeout_sec = max(0.0, float(acquire_timeout_sec))
        self._sem = threading.BoundedSemaphore(self.max_concurrent)
        self._lock = threading.Lock()
        self.active = 0
        self.rejected_total = 0

    @contextmanager
    def acquire(self) -> Iterator[None]:
        got = self._sem.acquire(timeout=self.acquire_timeout_sec)
        if not got:
            with self._lock:
                self.rejected_total += 1
            raise BulkheadRejectedError(self.name, self.max_concurrent)
        with self._lock:
            self.active += 1
        try:
            yield
        finally:
            with self._lock:
                self.active = max(0, self.active - 1)
            self._sem.release()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "pool": self.name,
                "active": self.active,
                "max_concurrent": self.max_concurrent,
                "rejected_total": self.rejected_total,
            }


@dataclass
class AdmissionDecision:
    allowed: bool
    priority: Priority
    inflight: int
    limit: int
    reason: str = "ok"


class AdaptiveConcurrencyLimiter:
    """
    Priority-aware AIMD adaptive concurrency controller inspired by Uber Cinnamon.

    - Aggregates each tuning interval (default 8 completions) into an interval p90 and updates
      EWMA `smoothed_p90_ms = 0.65 * interval_p90 + 0.35 * prev_smoothed_p90`.
    - If smoothed p90 > target_latency_ms * 1.25: multiplicative decrease (x 0.80, floored at min_limit).
    - If smoothed p90 <= target_latency_ms: additive increase (+1, capped at max_limit).
    - Priority shedding thresholds:
        * P2 sheds above 70% of dynamic limit
        * P1 sheds above 90% of dynamic limit
        * P0 sheds only above 100% of hard ceiling (never starved by P1/P2 bursts)
    """

    def __init__(
        self,
        initial_limit: int = 24,
        min_limit: int = 4,
        max_limit: int = 64,
        target_latency_ms: float = 450.0,
        interval_samples: int = 8,
    ) -> None:
        self.min_limit = max(2, int(min_limit))
        self.max_limit = max(self.min_limit, int(max_limit))
        self.limit = float(max(self.min_limit, min(initial_limit, self.max_limit)))
        self.target_latency_ms = float(target_latency_ms)
        self.interval_samples = max(4, int(interval_samples))
        self._interval_buf: list[float] = []
        self._smoothed_p90_ms: float | None = None
        self._lock = threading.Lock()
        self.inflight = 0
        self.shed_total: dict[str, int] = {"P0": 0, "P1": 0, "P2": 0}

    def try_admit(self, priority: Priority) -> AdmissionDecision:
        with self._lock:
            cur_limit = round(self.limit)
            threshold = (
                cur_limit
                if priority == "P0"
                else (
                    max(2, math.floor(cur_limit * 0.90))
                    if priority == "P1"
                    else max(1, math.floor(cur_limit * 0.70))
                )
            )
            if self.inflight >= threshold:
                self.shed_total[priority] += 1
                return AdmissionDecision(
                    allowed=False,
                    priority=priority,
                    inflight=self.inflight,
                    limit=cur_limit,
                    reason=f"adaptive_load_shed_{priority}",
                )
            self.inflight += 1
            return AdmissionDecision(
                allowed=True,
                priority=priority,
                inflight=self.inflight,
                limit=cur_limit,
            )

    def release(self, latency_ms: float, is_server_error: bool = False) -> None:
        with self._lock:
            self.inflight = max(0, self.inflight - 1)
            effective_ms = (
                max(latency_ms, self.target_latency_ms * 2.0)
                if is_server_error
                else max(0.1, float(latency_ms))
            )
            self._interval_buf.append(effective_ms)

            if len(self._interval_buf) >= self.interval_samples:
                ordered = sorted(self._interval_buf)
                interval_p90 = ordered[int(0.90 * (len(ordered) - 1))]
                self._interval_buf.clear()

                if self._smoothed_p90_ms is None:
                    self._smoothed_p90_ms = interval_p90
                else:
                    self._smoothed_p90_ms = 0.65 * interval_p90 + 0.35 * self._smoothed_p90_ms

                if self._smoothed_p90_ms > self.target_latency_ms * 1.25:
                    self.limit = max(float(self.min_limit), self.limit * 0.80)
                elif self._smoothed_p90_ms <= self.target_latency_ms:
                    self.limit = min(float(self.max_limit), self.limit + 1.0)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "inflight": self.inflight,
                "dynamic_limit": round(self.limit),
                "min_limit": self.min_limit,
                "max_limit": self.max_limit,
                "target_latency_ms": self.target_latency_ms,
                "smoothed_p90_ms": round(float(self._smoothed_p90_ms or 0.0), 2),
                "shed_total": dict(self.shed_total),
            }


class FeatureFlagStore:
    """
    Zero-deploy runtime kill switches (Redis-backed with safe local cache fallback).
    If Redis is unreachable, continues serving last-known or safe default flags without crashing.
    """

    def __init__(self, redis_client: Any = None, key: str = "apriori:feature_flags") -> None:
        self.redis = redis_client
        self.key = key
        self._lock = threading.Lock()
        self._cache: dict[str, bool] = dict(DEFAULT_FLAGS)
        self._last_sync = 0.0
        self.poll_interval_sec = 5.0

    def _refresh_if_stale(self) -> None:
        now = time.time()
        if self.redis is None or (now - self._last_sync) < self.poll_interval_sec:
            return
        try:
            raw = self.redis.get(self.key)
            if raw:
                loaded = json.loads(raw)
                if isinstance(loaded, dict):
                    with self._lock:
                        for k in DEFAULT_FLAGS:
                            if k in loaded:
                                self._cache[k] = bool(loaded[k])
            self._last_sync = now
        except Exception:
            self._last_sync = now

    def is_enabled(self, flag_name: str) -> bool:
        self._refresh_if_stale()
        with self._lock:
            return bool(self._cache.get(flag_name, DEFAULT_FLAGS.get(flag_name, False)))

    def set_flag(self, flag_name: str, enabled: bool) -> dict[str, bool]:
        if flag_name not in DEFAULT_FLAGS:
            raise KeyError(f"Unknown feature flag: {flag_name}")
        with self._lock:
            self._cache[flag_name] = bool(enabled)
            snap = dict(self._cache)
        if self.redis is not None:
            with suppress(Exception):
                self.redis.set(self.key, json.dumps(snap))
        return snap

    def all_flags(self) -> dict[str, bool]:
        self._refresh_if_stale()
        with self._lock:
            return dict(self._cache)


milp_bulkhead = BulkheadPool(
    "milp_cpu",
    max_concurrent=int(os.getenv("BULKHEAD_MILP_MAX", "4")),
    acquire_timeout_sec=0.15,
)
approval_bulkhead = BulkheadPool(
    "approval_cp",
    max_concurrent=int(os.getenv("BULKHEAD_APPROVAL_MAX", "8")),
    acquire_timeout_sec=0.25,
)
llm_bulkhead = BulkheadPool(
    "llm_io",
    max_concurrent=int(os.getenv("BULKHEAD_LLM_MAX", "6")),
    acquire_timeout_sec=0.10,
)
adaptive_limiter = AdaptiveConcurrencyLimiter(
    initial_limit=int(os.getenv("ADAPTIVE_INIT_LIMIT", "24")),
    min_limit=int(os.getenv("ADAPTIVE_MIN_LIMIT", "4")),
    max_limit=int(os.getenv("ADAPTIVE_MAX_LIMIT", "64")),
    target_latency_ms=float(os.getenv("ADAPTIVE_TARGET_MS", "450")),
)
