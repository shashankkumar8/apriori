"""
Apriori Flow B — Canonical Lock-Ordered Approval Saga & Idempotency Persistence (Strict CP).

Canonical Lock Order (prevents deadlocks & stale-edit budget contention):
  BEGIN;
    SET LOCAL lock_timeout = '1500ms';
    SET LOCAL statement_timeout = '3000ms';
    1. plan_revisions Optimistic CAS + atomic HMAC-SHA256 receipt write
    2. campaign_budgets SELECT ... FOR UPDATE + deduction
    3. outbox_events INSERT (same ACID commit)
  COMMIT;
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException

from backend.app.compliance import sign_decision_receipt
from backend.app.db import app_connection
from backend.app.ledger import append_ledger_entry_in_tx


def hash_request_body(body_dict: dict[str, Any]) -> str:
    raw = json.dumps(body_dict, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def check_idempotency(idempotency_key: str | None, req_hash: str) -> dict[str, Any] | None:
    if not idempotency_key:
        return None
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT request_hash, status_code, response_json
            FROM public.idempotency_keys
            WHERE idempotency_key = %s AND expires_at > now();
            """,
            (idempotency_key,),
        )
        row = cur.fetchone()
        if not row:
            return None
        stored_hash, status_code, resp_json = row
        if stored_hash != req_hash:
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key reused with a different request payload.",
            )
        return {"status_code": int(status_code), "response_json": resp_json}


def store_idempotency(
    idempotency_key: str | None,
    req_hash: str,
    status_code: int,
    response_dict: dict[str, Any],
    ttl_hours: int = 24,
) -> None:
    if not idempotency_key:
        return
    expires = datetime.now(UTC) + timedelta(hours=ttl_hours)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.idempotency_keys (
                idempotency_key, request_hash, status_code, response_json, expires_at
            ) VALUES (%s, %s, %s, %s::jsonb, %s)
            ON CONFLICT (idempotency_key) DO NOTHING;
            """,
            (idempotency_key, req_hash, status_code, json.dumps(response_dict), expires),
        )
        conn.commit()


def persist_draft_revision(plan_dict: dict[str, Any]) -> None:
    """Persists an immutable DRAFT revision to public.plan_revisions."""
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.plan_revisions (
                id, parent_revision_id, budget_id, version, status, allocated_inr,
                constraints_json, plan_artifact_json, diff_json,
                dataset_sha256, feature_schema_ver, model_artifact_sha256, plan_hash,
                prompt_hash, model_id, firewall_verdict, fallback_reason
            ) VALUES (
                %s, %s, %s, %s, 'DRAFT', %s,
                %s::jsonb, %s::jsonb, %s::jsonb,
                %s, %s, %s, %s,
                %s, %s, %s, %s
            );
            """,
            (
                plan_dict["plan_id"],
                plan_dict.get("parent_revision_id"),
                plan_dict["constraints"]["budget_id"],
                int(plan_dict["version"]),
                int(plan_dict["allocated_inr"]),
                json.dumps(plan_dict["constraints"]),
                json.dumps(plan_dict),
                (
                    json.dumps(plan_dict.get("diff_from_parent"))
                    if plan_dict.get("diff_from_parent")
                    else None
                ),
                plan_dict["dataset_sha256"],
                plan_dict["feature_schema_ver"],
                plan_dict["model_artifact_sha256"],
                plan_dict["plan_hash"],
                plan_dict.get("prompt_hash"),
                plan_dict.get("model_id"),
                plan_dict["firewall_verdict"],
                plan_dict.get("fallback_reason"),
            ),
        )
        conn.commit()


def execute_approval_saga_step1(
    plan_id: str,
    expected_version: int,
    budget_id: str,
    approver_role: str,
    webhook_url: str | None = None,
    whatsapp_recipient: str | None = None,
) -> dict[str, Any]:
    """
    Canonical Lock-Ordered ACID commit:
      (1) Optimistic CAS on plan_revisions + atomic HMAC-SHA256 receipt
      (2) Pessimistic FOR UPDATE lock on campaign_budgets
      (3) Transactional Outbox insert
    """
    event_id = f"EVT-{uuid.uuid4().hex[:16]}"
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '1500ms';")
        cur.execute("SET LOCAL statement_timeout = '3000ms';")

        cur.execute(
            "SELECT version, status, allocated_inr, plan_hash FROM public.plan_revisions WHERE id = %s;",
            (plan_id,),
        )
        existing = cur.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail=f"Plan revision {plan_id} not found.")

        cur_ver, cur_status, allocated_inr, plan_hash = existing
        if cur_status != "DRAFT" or int(cur_ver) != int(expected_version):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Optimistic lock conflict: expected DRAFT v{expected_version}, "
                    f"found {cur_status} v{cur_ver}."
                ),
            )

        receipt_hmac = sign_decision_receipt(plan_hash, int(allocated_inr), budget_id)

        # Step 1: Optimistic CAS update (fails cleanly before touching budget row lock)
        cur.execute(
            """
            UPDATE public.plan_revisions
               SET status = 'APPROVED_PENDING_DISPATCH',
                   version = version + 1,
                   receipt_hmac = %s,
                   approved_at = now()
             WHERE id = %s AND version = %s AND status = 'DRAFT'
             RETURNING version, allocated_inr;
            """,
            (receipt_hmac, plan_id, expected_version),
        )
        cas_row = cur.fetchone()
        if not cas_row:
            conn.rollback()
            raise HTTPException(
                status_code=409, detail="Concurrent modification conflict on plan_revisions."
            )

        new_version, committed_inr = int(cas_row[0]), int(cas_row[1])

        # Step 2: Pessimistic lock on campaign_budgets (prevents double-spend race)
        cur.execute(
            "SELECT remaining_inr FROM public.campaign_budgets WHERE id = %s FOR UPDATE;",
            (budget_id,),
        )
        b_row = cur.fetchone()
        if not b_row:
            conn.rollback()
            raise HTTPException(status_code=404, detail=f"Budget {budget_id} not found.")

        remaining = int(b_row[0])
        if remaining < committed_inr:
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Insufficient budget remaining (INR {remaining:,} < committed INR {committed_inr:,})."
                ),
            )

        new_remaining = remaining - committed_inr
        cur.execute(
            "UPDATE public.campaign_budgets SET remaining_inr = %s, updated_at = now() WHERE id = %s;",
            (new_remaining, budget_id),
        )
        append_ledger_entry_in_tx(
            cur,
            budget_id,
            "DEBIT_COMMIT",
            -committed_inr,
            new_remaining,
            plan_id=plan_id,
            idempotency_key=event_id,
        )

        # Step 3: Transactional Outbox write inside the exact same commit
        outbox_payload = {
            "event_id": event_id,
            "plan_id": plan_id,
            "budget_id": budget_id,
            "allocated_inr": committed_inr,
            "remaining_inr": new_remaining,
            "plan_hash": plan_hash,
            "receipt_hmac": receipt_hmac,
            "approver_role": approver_role,
            "webhook_url": webhook_url,
            "whatsapp_recipient": whatsapp_recipient,
        }
        cur.execute(
            """
            INSERT INTO public.outbox_events (event_id, aggregate_id, event_type, payload_json)
            VALUES (%s, %s, 'PLAN_APPROVED', %s::jsonb);
            """,
            (event_id, plan_id, json.dumps(outbox_payload)),
        )
        conn.commit()

    return {
        "plan_id": plan_id,
        "version": new_version,
        "status": "APPROVED_PENDING_DISPATCH",
        "allocated_inr": committed_inr,
        "remaining_inr": new_remaining,
        "plan_hash": plan_hash,
        "receipt_hmac": receipt_hmac,
        "outbox_event_id": event_id,
    }
