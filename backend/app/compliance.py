"""
Apriori Trust, Cryptographic Signing (HMAC-SHA256), ASCI Compliance & CSV Formula Injection Sanitizer.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
import time
from typing import Any

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
PII_SCRUB_RE = re.compile(
    r"(\b[\w\.-]+@[\w\.-]+\.\w+\b|AIza[0-9A-Za-z_\-]{20,}|Bearer\s+[A-Za-z0-9\._\-]+|\+?\d{10,15})",
    re.IGNORECASE,
)


def get_hmac_secret() -> str:
    return os.getenv("HMAC_RECEIPT_SECRET", "apriori-local-dev-hmac-secret-change-in-prod")


def compute_plan_hash(plan_payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 hash of canonical allocation state for cryptographic audit lineage."""
    canonical = {
        "allocated_inr": plan_payload.get("allocated_inr"),
        "allocations": [
            {
                "creator_alias_id": a["creator_alias_id"],
                "posts": a["posts"],
                "total_fee_inr": a["total_fee_inr"],
                "pred_views_q50": a["pred_views_q50"],
            }
            for a in plan_payload.get("allocations", [])
        ],
        "dataset_sha256": plan_payload.get("dataset_sha256"),
        "model_artifact_sha256": plan_payload.get("model_artifact_sha256"),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def sign_decision_receipt(
    plan_hash: str,
    allocated_inr: int,
    budget_id: str,
    secret: str | None = None,
) -> str:
    """Signs an approved campaign commitment using HMAC-SHA256."""
    key = (secret or get_hmac_secret()).encode()
    msg = f"{plan_hash}|{int(allocated_inr)}|{budget_id}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def verify_decision_receipt(
    plan_hash: str,
    allocated_inr: int,
    budget_id: str,
    receipt_hmac: str,
    secret: str | None = None,
) -> bool:
    """Constant-time verification catching even a single INR 1 tamper."""
    expected = sign_decision_receipt(plan_hash, allocated_inr, budget_id, secret=secret)
    return hmac.compare_digest(expected, (receipt_hmac or "").strip())


def sign_webhook_headers(
    payload_bytes: bytes,
    timestamp_unix: int | None = None,
    nonce: str | None = None,
    secret: str | None = None,
) -> dict[str, str]:
    """Generates replay-windowed HMAC webhook headers (timestamp + nonce + v1 signature)."""
    ts = int(timestamp_unix if timestamp_unix is not None else time.time())
    nc = nonce or hashlib.sha256(f"{ts}:{len(payload_bytes)}".encode()).hexdigest()[:16]
    key = (secret or get_hmac_secret()).encode()
    signed_content = f"{ts}.{nc}.".encode() + payload_bytes
    sig = hmac.new(key, signed_content, hashlib.sha256).hexdigest()
    return {
        "X-Apriori-Timestamp": str(ts),
        "X-Apriori-Nonce": nc,
        "X-Apriori-Signature": f"t={ts},v1={sig}",
    }


def verify_webhook_signature(
    payload_bytes: bytes,
    timestamp_header: str,
    nonce_header: str,
    signature_header: str,
    max_skew_sec: int = 300,
    now_unix: int | None = None,
    secret: str | None = None,
) -> bool:
    """Verifies constant-time HMAC signature within +/- 5-minute replay window."""
    try:
        ts = int(timestamp_header)
    except (TypeError, ValueError):
        return False

    now = int(now_unix if now_unix is not None else time.time())
    if abs(now - ts) > max_skew_sec:
        return False

    match = re.search(r"v1=([0-9a-f]{64})", signature_header or "")
    if not match:
        return False

    key = (secret or get_hmac_secret()).encode()
    expected = hmac.new(
        key, f"{ts}.{nonce_header}.".encode() + payload_bytes, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, match.group(1))


def sanitize_csv_cell(value: Any) -> str:
    """Neutralizes Excel/Sheets CSV formula injection (=, +, -, @, tab, CR)."""
    text = "" if value is None else str(value)
    text = text.replace("\x00", "")
    if text and text[0] in FORMULA_PREFIXES:
        return "'" + text
    return text


def export_sanitized_csv(allocations: list[dict[str, Any]]) -> str:
    """Exports an allocation slate as a formula-injection-safe CSV string."""
    buf = io.StringIO()
    cols = [
        "creator_alias_id",
        "vertical",
        "format_type",
        "posts",
        "total_fee_inr",
        "walk_away_price_inr",
        "package_views_q10",
        "package_views_q50",
        "package_views_q90",
        "support_badge",
        "audit_state",
        "causal_rationale",
    ]
    writer = csv.writer(buf)
    writer.writerow(cols)
    for row in allocations:
        writer.writerow([sanitize_csv_cell(row.get(c, "")) for c in cols])
    return buf.getvalue()


def scrub_sensitive_for_dlq(payload: Any) -> Any:
    """Redacts emails, bearer tokens, API keys, and phone numbers prior to DLQ persistence."""
    if isinstance(payload, dict):
        return {
            k: (
                "[REDACTED]"
                if any(s in k.lower() for s in ("token", "secret", "key", "phone", "recipient"))
                else scrub_sensitive_for_dlq(v)
            )
            for k, v in payload.items()
        }
    if isinstance(payload, list):
        return [scrub_sensitive_for_dlq(v) for v in payload]
    if isinstance(payload, str):
        return PII_SCRUB_RE.sub("[REDACTED]", payload)
    return payload


def build_compliance_and_attribution_addendum(
    allocations: list[dict[str, Any]],
    vertical: str,
) -> dict[str, Any]:
    """Generates ASCI disclosure checklist, restricted-category screen, and Pre-Spend Attribution lock."""
    attribution_rows = [
        {
            "creator_alias_id": a["creator_alias_id"],
            "promo_code": f"APRIORI_{a['creator_alias_id'].replace('-', '')}",
            "utm_template": (
                f"?utm_source=youtube&utm_medium=creator&utm_campaign={vertical}"
                f"&utm_content={a['creator_alias_id']}"
            ),
            "whitelisting_window_days": 30,
            "disclosure_mandate": (
                "Superimpose #Ad or #Sponsored continuously on-screen (Shorts <=60s: full duration; "
                "Long-form: upfront first 2 lines + verbal mention within first 30s) in video language."
            ),
        }
        for a in allocations
    ]

    claim_guardrails = [
        "ASCI Influencer Guidelines: Upfront, hard-to-miss disclosure label (#Ad / #Sponsored / #PaidPartnership) mandatory in video language.",
        "Online Gaming Act, 2025 (Sec. 6): Zero co-promotion or cross-linking to online money-game advertisements.",
        "YouTube API Policy (Sec. III.E.4): Forecast bounds are labeled Apriori Derived Estimates; raw API metadata follows 30-day TTL hygiene.",
    ]
    if vertical == "skincare_beauty":
        claim_guardrails.append(
            "Personal Care Claims: Require documented SPF / dermatological test substantiation before approving efficacy scripts."
        )

    return {
        "asci_required_labels": ["#Ad", "#Sponsored", "#PaidPartnership"],
        "claim_guardrails": claim_guardrails,
        "attribution_locks": attribution_rows,
    }
