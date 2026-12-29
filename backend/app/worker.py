"""
Apriori Async Outbox Relay, Redis Streams Consumer (XAUTOCLAIM), Signed Webhooks,
Meta WhatsApp Cloud API (Graph API v21.0) Sandbox Adapter & Dead Letter Queue (DLQ).

Usage:
    python -m backend.app.worker                 # Continuous outbox + stream consumer
    python -m backend.app.worker --once          # Drain pending outbox & stream once (for CI/tests)
    python -m backend.app.worker --replay-dlq    # Replay dead_letter_events cleanly
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import time
from typing import Any

import httpx

from backend.app.cache import DistributedLock, get_redis_client
from backend.app.compliance import scrub_sensitive_for_dlq, sign_webhook_headers
from backend.app.db import app_connection
from backend.app.slo_burn import inbox_already_processed, record_inbox_processed

STREAM_KEY = "apriori:outbox:stream"
DLQ_STREAM_KEY = "apriori:dlq"
GROUP_NAME = "apriori-workers"
CONSUMER_NAME = f"worker-{os.getpid()}"
MAX_DELIVERY_ATTEMPTS = 5


def build_whatsapp_template_payload(
    recipient_phone: str,
    plan_id: str,
    allocated_inr: int,
    receipt_hmac: str,
    template_name: str = "apriori_cfo_approval_v1",
) -> dict[str, Any]:
    """Builds a Meta WhatsApp Cloud API (Graph API v21.0) utility template payload."""
    return {
        "messaging_product": "whatsapp",
        "to": recipient_phone,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": "en"},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": plan_id},
                        {"type": "text", "text": f"INR {allocated_inr:,}"},
                        {"type": "text", "text": receipt_hmac[:16]},
                    ],
                }
            ],
        },
    }


def _record_delivery_attempt(
    event_id: str,
    channel: str,
    attempt_no: int,
    status: str,
    http_status: int | None,
    error_summary: str | None = None,
) -> None:
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.delivery_attempts (
                event_id, channel, attempt_no, status, http_status, error_summary
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (event_id, channel, attempt_no) DO NOTHING;
            """,
            (event_id, channel, attempt_no, status, http_status, error_summary),
        )
        conn.commit()


def _persist_dlq(
    event_id: str, channel: str, payload: dict[str, Any], reason: str, r_client: Any
) -> None:
    sanitized = scrub_sensitive_for_dlq(payload)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.dead_letter_events (
                event_id, channel, sanitized_payload, failure_reason
            ) VALUES (%s, %s, %s::jsonb, %s);
            """,
            (event_id, channel, json.dumps(sanitized), reason[:500]),
        )
        cur.execute(
            """
            UPDATE public.plan_revisions
               SET status = 'APPROVAL_FAILED'
             WHERE id = %s AND status = 'APPROVED_PENDING_DISPATCH';
            """,
            (payload.get("plan_id"),),
        )
        conn.commit()
    with contextlib.suppress(Exception):
        r_client.xadd(
            DLQ_STREAM_KEY, {"event_id": event_id, "channel": channel, "reason": reason[:200]}
        )


def dispatch_event_channels(
    payload: dict[str, Any],
    r_client: Any,
    max_attempts: int = MAX_DELIVERY_ATTEMPTS,
    force_fail_channel: str | None = None,
) -> dict[str, str]:
    """Dispatches signed webhook + Meta WhatsApp template (local signed sandbox by default)."""
    event_id = str(payload["event_id"])
    results: dict[str, str] = {}

    webhook_url = payload.get("webhook_url")
    body_bytes = json.dumps(payload, sort_keys=True).encode()
    headers = {"Content-Type": "application/json", **sign_webhook_headers(body_bytes)}

    webhook_ok = False
    with app_connection() as conn, conn.cursor() as cur:
        if inbox_already_processed(cur, event_id, GROUP_NAME, "webhook"):
            webhook_ok = True
            results["webhook"] = "ALREADY_PROCESSED"
    if not webhook_ok:
        for attempt in range(1, max_attempts + 1):
            try:
                if force_fail_channel == "webhook":
                    raise httpx.ConnectError("Simulated webhook failure")
                if webhook_url and webhook_url.startswith("http"):
                    with httpx.Client(
                        timeout=httpx.Timeout(connect=2.0, read=5.0, write=3.0, pool=3.0)
                    ) as client:
                        resp = client.post(webhook_url, content=body_bytes, headers=headers)
                        resp.raise_for_status()
                        code = resp.status_code
                else:
                    code = 200
                _record_delivery_attempt(event_id, "webhook", attempt, "SUCCEEDED", code)
                with app_connection() as conn, conn.cursor() as cur:
                    record_inbox_processed(cur, event_id, GROUP_NAME, "webhook", "DISPATCHED")
                    conn.commit()
                webhook_ok = True
                results["webhook"] = "SUCCEEDED"
                break
            except Exception as exc:
                _record_delivery_attempt(event_id, "webhook", attempt, "FAILED", None, str(exc)[:200])
                if attempt == max_attempts:
                    _persist_dlq(event_id, "webhook", payload, str(exc), r_client)
                    with app_connection() as conn, conn.cursor() as cur:
                        record_inbox_processed(cur, event_id, GROUP_NAME, "webhook", "DLQ")
                        conn.commit()
                    results["webhook"] = "DLQ"

    sandbox_mode = os.getenv("WHATSAPP_SANDBOX_MODE", "true").lower() == "true"
    wa_token = os.getenv("META_WHATSAPP_TOKEN", "").strip()
    wa_phone_id = os.getenv("META_PHONE_NUMBER_ID", "").strip()
    recipient = payload.get("whatsapp_recipient") or "910000000000"
    wa_payload = build_whatsapp_template_payload(
        recipient,
        str(payload["plan_id"]),
        int(payload["allocated_inr"]),
        str(payload["receipt_hmac"]),
    )

    wa_ok = False
    with app_connection() as conn, conn.cursor() as cur:
        if inbox_already_processed(cur, event_id, GROUP_NAME, "whatsapp_graph"):
            wa_ok = True
            results["whatsapp_graph"] = "ALREADY_PROCESSED"
    if not wa_ok:
        for attempt in range(1, max_attempts + 1):
            try:
                if force_fail_channel == "whatsapp_graph":
                    raise httpx.ConnectError("Simulated WhatsApp Graph API failure")
                if not sandbox_mode and wa_token and wa_phone_id:
                    url = f"https://graph.facebook.com/v21.0/{wa_phone_id}/messages"
                    with httpx.Client(
                        timeout=httpx.Timeout(connect=2.0, read=5.0, write=3.0, pool=3.0)
                    ) as client:
                        resp = client.post(
                            url,
                            headers={
                                "Authorization": f"Bearer {wa_token}",
                                "Content-Type": "application/json",
                            },
                            json=wa_payload,
                        )
                        resp.raise_for_status()
                        code = resp.status_code
                else:
                    code = 200
                _record_delivery_attempt(event_id, "whatsapp_graph", attempt, "SUCCEEDED", code)
                with app_connection() as conn, conn.cursor() as cur:
                    record_inbox_processed(cur, event_id, GROUP_NAME, "whatsapp_graph", "DISPATCHED")
                    conn.commit()
                wa_ok = True
                results["whatsapp_graph"] = "SUCCEEDED"
                break
            except Exception as exc:
                _record_delivery_attempt(
                    event_id, "whatsapp_graph", attempt, "FAILED", None, str(exc)[:200]
                )
                if attempt == max_attempts:
                    _persist_dlq(event_id, "whatsapp_graph", payload, str(exc), r_client)
                    with app_connection() as conn, conn.cursor() as cur:
                        record_inbox_processed(cur, event_id, GROUP_NAME, "whatsapp_graph", "DLQ")
                        conn.commit()
                    results["whatsapp_graph"] = "DLQ"

    if webhook_ok and wa_ok:
        with app_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE public.plan_revisions SET status = 'APPROVED_DISPATCHED' "
                "WHERE id = %s AND status = 'APPROVED_PENDING_DISPATCH';",
                (payload["plan_id"],),
            )
            conn.commit()
    return results


def relay_outbox_to_stream(r_client: Any) -> int:
    """Publishes unpublished outbox_events rows into Redis Streams durably."""
    published = 0
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT event_id, payload_json
            FROM public.outbox_events
            WHERE published_at IS NULL
            ORDER BY created_at ASC
            LIMIT 25
            FOR UPDATE SKIP LOCKED;
            """
        )
        rows = cur.fetchall()
        for event_id, payload_json in rows:
            r_client.xadd(STREAM_KEY, {"event_id": event_id, "payload": json.dumps(payload_json)})
            cur.execute(
                "UPDATE public.outbox_events SET published_at = now() WHERE event_id = %s;",
                (event_id,),
            )
            published += 1
        conn.commit()
    return published


def ensure_consumer_group(r_client: Any) -> None:
    with contextlib.suppress(Exception):
        r_client.xgroup_create(STREAM_KEY, GROUP_NAME, id="0", mkstream=True)


def drain_stream_once(r_client: Any, force_fail_channel: str | None = None) -> int:
    """Claims idle crashed messages via XAUTOCLAIM (30s) and processes new Redis Stream entries."""
    ensure_consumer_group(r_client)
    processed = 0

    try:
        claimed = r_client.xautoclaim(
            STREAM_KEY, GROUP_NAME, CONSUMER_NAME, min_idle_time=30_000, start_id="0-0", count=10
        )
        claimed_msgs = claimed[1] if isinstance(claimed, (list, tuple)) and len(claimed) > 1 else []
    except Exception:
        claimed_msgs = []

    new_res = r_client.xreadgroup(GROUP_NAME, CONSUMER_NAME, {STREAM_KEY: ">"}, count=10, block=200)
    new_msgs = new_res[0][1] if new_res else []

    for msg_id, fields in list(claimed_msgs) + list(new_msgs):
        payload = json.loads(fields["payload"])
        dispatch_event_channels(payload, r_client, force_fail_channel=force_fail_channel)
        r_client.xack(STREAM_KEY, GROUP_NAME, msg_id)
        processed += 1

    return processed


def replay_dlq(r_client: Any) -> int:
    """Replays un-replayed dead_letter_events cleanly."""
    replayed = 0
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT dlq_id, event_id FROM public.dead_letter_events WHERE replayed_at IS NULL ORDER BY dlq_id ASC;"
        )
        rows = cur.fetchall()
        for dlq_id, event_id in rows:
            cur.execute(
                "UPDATE public.outbox_events SET published_at = NULL WHERE event_id = %s;",
                (event_id,),
            )
            cur.execute(
                "UPDATE public.dead_letter_events SET replayed_at = now() WHERE dlq_id = %s;",
                (dlq_id,),
            )
            replayed += 1
        conn.commit()
    if replayed:
        relay_outbox_to_stream(r_client)
    print(f"[DLQ REPLAY] Re-queued {replayed} dead-letter event(s).")
    return replayed


def run_worker_cycle(force_fail_channel: str | None = None) -> tuple[int, int]:
    r_client = get_redis_client()
    lock = DistributedLock(r_client, "lock:apriori:worker_leader", ttl_ms=10_000)
    if not lock.acquire():
        return 0, 0
    try:
        relayed = relay_outbox_to_stream(r_client)
        consumed = drain_stream_once(r_client, force_fail_channel=force_fail_channel)
        return relayed, consumed
    finally:
        lock.release()


def main() -> None:
    parser = argparse.ArgumentParser(description="Apriori Outbox & Stream Worker")
    parser.add_argument("--once", action="store_true", help="Run a single relay + consume cycle")
    parser.add_argument("--replay-dlq", action="store_true", help="Re-queue dead letter events")
    args = parser.parse_args()

    r_client = get_redis_client()
    if args.replay_dlq:
        replay_dlq(r_client)
        return
    if args.once:
        relayed, consumed = run_worker_cycle()
        print(f"[WORKER] Relayed={relayed}, Consumed={consumed}")
        return

    print("[WORKER] Starting Apriori Outbox/Streams consumer loop...")
    while True:
        run_worker_cycle()
        time.sleep(1.0)


if __name__ == "__main__":
    main()
