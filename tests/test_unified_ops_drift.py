"""Unified Cloud, Security, SRE & MLOps Gates: SSRF, Admin Token, Rate Limit, FinOps, /ready & PSI/KS Drift."""

from __future__ import annotations

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.ops import (
    OpsRegistry,
    StructuredJsonLogger,
    evaluate_readiness,
    install,
    parse_or_create_traceparent,
    webhook_allowed,
)
from ml.drift import psi, report


def test_webhook_ssrf_guard_blocks_imds_localhost_and_http(monkeypatch) -> None:
    monkeypatch.setenv("WEBHOOK_ALLOWLIST", "hooks.example.com,api.live2.ai")
    assert webhook_allowed(None) is True
    assert webhook_allowed("https://hooks.example.com/notify") is True
    for bad in (
        "http://169.254.169.254/latest/meta-data/",
        "https://localhost/internal",
        "https://127.0.0.1/admin",
        "http://hooks.example.com/insecure",
        "https://evil.attacker.tld/steal",
    ):
        assert webhook_allowed(bad) is False


def test_admin_auth_rate_limit_headers_and_traceparent(monkeypatch) -> None:
    from backend.app.ops import ops_registry

    ops_registry._fallback_hits.clear()
    monkeypatch.setenv("ADMIN_TOKEN", "super-secret-admin-token")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")

    class RedisDown:
        def __getattr__(self, name: str):
            raise ConnectionError("redis unavailable")

    app = FastAPI()
    install(app, RedisDown())
    app.post("/api/ping")(lambda: {"ok": True})
    app.post("/api/cron/ttl-purge")(lambda: {"ok": True})
    client = TestClient(app)

    # Liveness probe stays DB-free 200
    assert client.get("/healthz").status_code == 200

    # Admin routes reject missing/wrong token, allow exact token
    assert client.get("/metrics").status_code == 401
    assert client.post("/api/cron/ttl-purge").status_code == 401
    m_res = client.get("/metrics", headers={"x-admin-token": "super-secret-admin-token"})
    assert m_res.status_code == 200
    assert "apriori_request_seconds_count" in m_res.text
    assert "apriori_finops_zero_token_ratio" in m_res.text

    # Security headers + W3C traceparent + per-IP rate limit (Redis down fallback)
    r1 = client.post("/api/ping")
    r2 = client.post("/api/ping")
    r3 = client.post("/api/ping")
    assert [r1.status_code, r2.status_code, r3.status_code] == [200, 200, 429]
    assert r1.headers["x-content-type-options"] == "nosniff"
    assert r1.headers["x-frame-options"] == "DENY"
    assert r1.headers["referrer-policy"] == "no-referrer"
    assert r1.headers["traceparent"].startswith("00-")


def test_readiness_drain_and_finops_registry() -> None:
    code_ok, body_ok = evaluate_readiness(False, lambda: True, lambda: True, True)
    assert code_ok == 200 and body_ok["ready"] is True

    code_drain, body_drain = evaluate_readiness(True, lambda: True, lambda: True, True)
    assert code_drain == 503 and body_drain["reason"] == "draining_sigterm"

    reg = OpsRegistry()
    reg.record_finops(used_llm=False)
    reg.record_finops(used_llm=True, estimated_tokens=400)
    prom = reg.render_prometheus("CLOSED")
    assert "apriori_finops_zero_token_ratio 0.5000" in prom
    assert "apriori_finops_estimated_tokens_total 400" in prom

    tid, tp = parse_or_create_traceparent(None)
    assert len(tid) == 32 and parse_or_create_traceparent(tp)[0] == tid
    log_line = StructuredJsonLogger("apriori-test").log("info", "ok", trace_id=tid)
    assert f'"trace_id":"{tid}"' in log_line


def test_unified_drift_psi_and_ks_report() -> None:
    rng = np.random.default_rng(1)
    base = rng.normal(size=3000)
    assert psi(base, rng.normal(size=3000)) < 0.10
    assert psi(base, rng.normal(1.2, 1.0, size=3000)) > 0.25

    df = pd.DataFrame({
        "split": ["train"] * 300 + ["cal"] * 150 + ["test"] * 300,
        "vertical": (["skincare_beauty", "tech_gadgets"] * 375),
        "log_views": np.concatenate([rng.normal(10, 0.8, 450), rng.normal(10.1, 0.8, 300)]),
        "fmt_median_log_views": rng.normal(10, 0.5, 750),
        "fmt_mad_log_views": rng.uniform(0.2, 0.6, 750),
        "ewma3_delta": rng.normal(0, 0.3, 750),
        "duration_sec": rng.uniform(30, 600, 750),
        "log_duration_sec": rng.uniform(3.4, 6.4, 750),
        "sponsor_density_60d": np.concatenate([rng.uniform(0, 0.2, 450), rng.uniform(0.5, 0.9, 300)]),
        "days_since_prev_upload": rng.uniform(1, 14, 750),
        "target_log_lift": rng.normal(0, 0.5, 750),
    })
    out = report(df)
    assert out["status"]["sponsor_density_60d"] == "retrain"
    assert out["retrain_recommended"] is True
    assert len(out["feature_details"]) >= 6
    assert len(out["vertical_target_drift"]) == 2
