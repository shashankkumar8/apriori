"""
Apriori Unified Production Security, SRE Observability & GenAI FinOps Layer.

Combines all security & SRE guardrails in one collision-free module:
  - Admin route authentication (`x-admin-token` via constant-time `secrets.compare_digest`)
  - Outbound webhook SSRF protection (HTTPS-only + explicit `WEBHOOK_ALLOWLIST`, blocks IMDS/localhost)
  - Proxy-safe per-IP POST rate limiting (Redis-backed with automatic in-process fallback)
  - Configurable `CORS_ORIGINS` + strict security headers (`nosniff`, `DENY`, `no-referrer`)
  - W3C `traceparent` propagation + Cloud Logging / CloudWatch structured JSON request logs
  - Four Golden Signals + GenAI FinOps Prometheus metrics at `GET /metrics`
  - Separate DB-free liveness (`GET /healthz`) and dependency-checked readiness (`GET /ready`, `GET /readyz`)
    supporting `SIGTERM` graceful drain.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from backend.app.db import app_connection
from backend.app.resilience import (
    adaptive_limiter,
    approval_bulkhead,
    classify_route_priority,
    llm_bulkhead,
    milp_bulkhead,
)
from backend.app.slo_burn import slo_burn_tracker

ARTIFACTS = Path(__file__).resolve().parents[2] / "ml" / "artifacts"
ADMIN_PATHS = ("/api/cron/", "/metrics", "/api/admin/")
SEC_BUCKETS = (0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0)


def cors_origins() -> list[str]:
    return [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]


def webhook_allowed(url: str | None) -> bool:
    """Only allowlisted HTTPS webhook hosts pass (prevents SSRF to 169.254.169.254 / localhost)."""
    if not url:
        return True
    allowed = {h.strip().lower() for h in os.getenv("WEBHOOK_ALLOWLIST", "").split(",") if h.strip()}
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and host in allowed


def client_ip(request: Request) -> str:
    """Trusts only the rightmost proxy-appended X-Forwarded-For entry, never a client-spoofed prefix."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "?"


def parse_or_create_traceparent(header_value: str | None) -> tuple[str, str]:
    """Parses W3C traceparent (`00-<32hex>-<16hex>-01`) or mints a fresh trace_id + traceparent."""
    if header_value:
        parts = header_value.strip().split("-")
        if len(parts) == 4 and len(parts[1]) == 32 and len(parts[2]) == 16:
            return parts[1], header_value.strip()
    trace_id = secrets.token_hex(16)
    span_id = secrets.token_hex(8)
    return trace_id, f"00-{trace_id}-{span_id}-01"


class StructuredJsonLogger:
    """Emits single-line JSON logs compatible with GCP Cloud Logging and AWS CloudWatch Logs."""

    def __init__(self, service_name: str = "apriori-api") -> None:
        self.service_name = service_name
        self._logger = logging.getLogger(service_name)
        if not self._logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False

    def log(self, severity: str, event: str, **fields: Any) -> str:
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": severity.upper(),
            "service": self.service_name,
            "event": event,
            **fields,
        }
        line = json.dumps(record, default=str, separators=(",", ":"))
        self._logger.info(line)
        return line


class OpsRegistry:
    """Thread-safe Four Golden Signals, FinOps token metering, and graceful-drain state."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = time.time()
        self.draining = False
        self._fallback_hits: Counter[tuple[str, int]] = Counter()
        self.requests_total: dict[tuple[str, str, int], int] = defaultdict(int)
        self.errors_5xx_total: dict[tuple[str, int], int] = defaultdict(int)
        self.sec_buckets: Counter[float] = Counter()
        self.sec_sum = 0.0
        self.sec_count = 0
        self.inflight = 0
        self.milp_inflight = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.rate_limited_total = 0
        self.ssrf_blocked_total = 0
        # GenAI FinOps (AWS Well-Architected GENCOST)
        self.llm_bypassed_total = 0
        self.llm_calls_total = 0
        self.llm_tokens_total = 0
        self.daily_token_cap = int(os.getenv("MAX_DAILY_LLM_TOKENS", "250000"))

    def mark_draining(self) -> None:
        with self._lock:
            self.draining = True

    def inc_inflight(self, delta: int) -> None:
        with self._lock:
            self.inflight = max(0, self.inflight + delta)

    def inc_milp_inflight(self, delta: int) -> None:
        with self._lock:
            self.milp_inflight = max(0, self.milp_inflight + delta)

    def record_http(self, method: str, route: str, status_code: int, took_sec: float) -> None:
        with self._lock:
            self.requests_total[(method, route, status_code)] += 1
            if status_code >= 500:
                self.errors_5xx_total[(route, status_code)] += 1
            self.sec_sum += float(took_sec)
            self.sec_count += 1
            for b in SEC_BUCKETS:
                if took_sec <= b:
                    self.sec_buckets[b] += 1

    def record_cache(self, hit: bool) -> None:
        with self._lock:
            if hit:
                self.cache_hits += 1
            else:
                self.cache_misses += 1

    def record_finops(self, used_llm: bool, estimated_tokens: int = 0) -> None:
        with self._lock:
            if used_llm:
                self.llm_calls_total += 1
                self.llm_tokens_total += max(0, int(estimated_tokens))
            else:
                self.llm_bypassed_total += 1

    def record_rate_limited(self) -> None:
        with self._lock:
            self.rate_limited_total += 1

    def record_ssrf_blocked(self) -> None:
        with self._lock:
            self.ssrf_blocked_total += 1

    def token_budget_available(self) -> bool:
        with self._lock:
            return self.llm_tokens_total < self.daily_token_cap

    def fallback_incr(self, key: str, window: int) -> int:
        with self._lock:
            if len(self._fallback_hits) > 10_000:
                self._fallback_hits.clear()
            self._fallback_hits[(key, window)] += 1
            return self._fallback_hits[(key, window)]

    def render_prometheus(self, circuit_breaker_state: str = "CLOSED") -> str:
        with self._lock:
            lines = [
                "# HELP apriori_request_seconds HTTP request latency histogram in seconds.",
                "# TYPE apriori_request_seconds histogram",
            ]
            lines += [f'apriori_request_seconds_bucket{{le="{b:g}"}} {self.sec_buckets[b]}' for b in SEC_BUCKETS]
            lines += [
                f'apriori_request_seconds_bucket{{le="+Inf"}} {self.sec_count}',
                f"apriori_request_seconds_sum {self.sec_sum:.3f}",
                f"apriori_request_seconds_count {self.sec_count}",
                "# TYPE apriori_http_requests_total counter",
            ]
            for (method, route, status), cnt in sorted(self.requests_total.items()):
                lines.append(
                    f'apriori_http_requests_total{{method="{method}",route="{route}",status="{status}"}} {cnt}'
                )
            lines.append("# TYPE apriori_http_errors_5xx_total counter")
            for (route, status), cnt in sorted(self.errors_5xx_total.items()):
                lines.append(f'apriori_http_errors_5xx_total{{route="{route}",status="{status}"}} {cnt}')

            tot_finops = self.llm_bypassed_total + self.llm_calls_total
            zero_tok_ratio = (self.llm_bypassed_total / tot_finops) if tot_finops else 1.0
            cb_open = 1 if circuit_breaker_state == "OPEN" else 0
            lim_snap = adaptive_limiter.snapshot()
            lines.extend([
                f"apriori_inflight_requests {self.inflight}",
                f"apriori_milp_inflight {self.milp_inflight}",
                f"apriori_adaptive_concurrency_limit {lim_snap['dynamic_limit']}",
                f'apriori_adaptive_shed_total{{priority="P0"}} {lim_snap["shed_total"]["P0"]}',
                f'apriori_adaptive_shed_total{{priority="P1"}} {lim_snap["shed_total"]["P1"]}',
                f'apriori_adaptive_shed_total{{priority="P2"}} {lim_snap["shed_total"]["P2"]}',
                f'apriori_bulkhead_rejected_total{{pool="milp_cpu"}} {milp_bulkhead.snapshot()["rejected_total"]}',
                f'apriori_bulkhead_rejected_total{{pool="approval_cp"}} {approval_bulkhead.snapshot()["rejected_total"]}',
                f'apriori_bulkhead_rejected_total{{pool="llm_io"}} {llm_bulkhead.snapshot()["rejected_total"]}',
                f'apriori_cache_events_total{{result="hit"}} {self.cache_hits}',
                f'apriori_cache_events_total{{result="miss"}} {self.cache_misses}',
                f"apriori_rate_limited_total {self.rate_limited_total}",
                f"apriori_ssrf_blocked_total {self.ssrf_blocked_total}",
                f"apriori_finops_llm_bypassed_total {self.llm_bypassed_total}",
                f"apriori_finops_llm_calls_total {self.llm_calls_total}",
                f"apriori_finops_zero_token_ratio {zero_tok_ratio:.4f}",
                f"apriori_finops_estimated_tokens_total {self.llm_tokens_total}",
                f"apriori_llm_circuit_breaker_open {cb_open}",
                f"apriori_uptime_seconds {time.time() - self.started_at:.1f}",
            ])
        return "\n".join(lines) + "\n"


ops_registry = OpsRegistry()
structured_logger = StructuredJsonLogger()


def evaluate_readiness(
    draining: bool,
    check_db_fn: Any,
    check_redis_fn: Any,
    artifacts_exist: bool,
) -> tuple[int, dict[str, Any]]:
    """Checks SIGTERM drain, model artifacts, Postgres corpus presence, and Redis health."""
    if draining:
        return 503, {"ready": False, "reason": "draining_sigterm", "checks": {}}

    checks: dict[str, bool] = {"model_artifacts": bool(artifacts_exist)}
    try:
        checks["database_with_corpus"] = bool(check_db_fn())
    except Exception:
        checks["database_with_corpus"] = False
    try:
        checks["redis"] = bool(check_redis_fn())
    except Exception:
        checks["redis"] = False

    ok = checks["model_artifacts"] and checks["database_with_corpus"]
    return (200 if ok else 503), {"ready": ok, "checks": checks}


def install(
    app: FastAPI,
    redis_client: Any,
    circuit_breaker: Any = None,
    feature_flags: Any = None,
) -> None:
    """Installs security middleware, rate limiter, adaptive concurrency, kill switches, traceparent, /healthz, /ready(z), and /metrics."""

    @app.middleware("http")
    async def guard(request: Request, call_next: Any):
        path = request.url.path
        trace_id, traceparent = parse_or_create_traceparent(request.headers.get("traceparent"))

        # 1. Admin authentication on /api/cron/*, /metrics, and /api/admin/*
        if path.startswith(ADMIN_PATHS):
            token = os.getenv("ADMIN_TOKEN", "")
            sent = request.headers.get("x-admin-token", "")
            if not token or not secrets.compare_digest(sent.encode(), token.encode()):
                return JSONResponse({"detail": "Admin token required."}, status_code=401)

        # 1b. Runtime maintenance_read_only kill switch (blocks non-admin POST mutations)
        if (
            feature_flags is not None
            and request.method == "POST"
            and path.startswith("/api/")
            and not path.startswith("/api/admin/")
            and not path.startswith("/api/cron/")
            and feature_flags.is_enabled("maintenance_read_only")
        ):
            return JSONResponse(
                {"detail": "Service temporarily in read-only maintenance mode."},
                status_code=503,
                headers={"Retry-After": "10"},
            )

        # 2. Per-IP POST rate limiting (Redis with in-process fallback when Redis is unreachable)
        if request.method == "POST" and path.startswith("/api/"):
            limit = int(os.getenv("RATE_LIMIT_PER_MIN", "60"))
            window = int(time.time() // 60)
            key = f"apriori:rl:{client_ip(request)}:{window}"
            try:
                used = int(redis_client.incr(key))
                redis_client.expire(key, 120)
            except Exception:
                used = ops_registry.fallback_incr(key, window)
            if used > limit:
                ops_registry.record_rate_limited()
                return JSONResponse(
                    {"detail": "Too many requests. Try again in a minute."},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )

        # 3. Priority-aware AIMD adaptive concurrency & load shedding (Uber Cinnamon pattern)
        admitted = adaptive_limiter.try_admit(classify_route_priority(path))
        if not admitted.allowed:
            return JSONResponse(
                {"detail": f"Server busy ({admitted.reason}). Retry shortly."},
                status_code=503,
                headers={"Retry-After": "2"},
            )

        ops_registry.inc_inflight(1)
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            took = time.perf_counter() - start
            ops_registry.inc_inflight(-1)
            adaptive_limiter.release(took * 1000.0, is_server_error=status_code >= 500)

        ops_registry.record_http(request.method, path, response.status_code, took)
        slo_burn_tracker.record(response.status_code)

        req_id = request.headers.get("X-Request-ID") or trace_id[:16]
        response.headers["X-Request-ID"] = req_id
        response.headers["traceparent"] = traceparent
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"

        if path.startswith("/api/"):
            structured_logger.log(
                "info" if response.status_code < 500 else "error",
                "http_request",
                trace_id=trace_id,
                method=request.method,
                path=path,
                status=response.status_code,
                latency_ms=round(took * 1000.0, 2),
            )
        return response

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        """Strictly DB-free liveness probe preventing cascading pod restarts on DB blips."""
        return {"status": "alive"}

    def _ready_handler() -> JSONResponse:
        def _check_db() -> bool:
            with app_connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1 FROM public.corpus_metadata LIMIT 1;")
                return cur.fetchone() is not None

        def _check_redis() -> bool:
            return bool(redis_client.ping())

        code, body = evaluate_readiness(
            draining=ops_registry.draining,
            check_db_fn=_check_db,
            check_redis_fn=_check_redis,
            artifacts_exist=(ARTIFACTS / "creator_intel_scores.json").exists(),
        )
        return JSONResponse(body, status_code=code)

    @app.get("/ready")
    def ready() -> JSONResponse:
        return _ready_handler()

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        return _ready_handler()

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        cb_state = circuit_breaker.state() if circuit_breaker is not None else "CLOSED"
        return ops_registry.render_prometheus(circuit_breaker_state=cb_state)
