"""
Apriori Append-Only Double-Entry Budget Ledger & Hash-Chain Reconciliation.

Modeled on financial payment ledgers used at Uber/Swiggy:
  - Every rupee mutation (`DEBIT_COMMIT`, `CREDIT_RELEASE`, `CREDIT_INIT`) appends an immutable
    row chained to `prev_entry_hash` via SHA-256.
  - `verify_ledger_chain()` detects both balance drift (`SUM(signed_amount_inr) != remaining_inr`)
    and any retrospective row tampering anywhere in the ledger history.
"""

from __future__ import annotations

import hashlib
from typing import Any


def compute_ledger_entry_hash(
    prev_hash: str,
    budget_id: str,
    entry_type: str,
    signed_amount_inr: int,
    balance_after_inr: int,
    plan_id: str | None = None,
) -> str:
    payload = f"{prev_hash}|{budget_id}|{plan_id or ''}|{entry_type}|{int(signed_amount_inr)}|{int(balance_after_inr)}"
    return hashlib.sha256(payload.encode()).hexdigest()


def verify_ledger_chain(
    entries: list[dict[str, Any]],
    expected_remaining_inr: int,
) -> dict[str, Any]:
    """
    Pure verifier auditing:
      1. Hash-chain integrity from GENESIS through the latest entry.
      2. Running-balance arithmetic (`prev_balance + signed_amount == balance_after`).
      3. Reconciliation against `campaign_budgets.remaining_inr`.
    """
    prev_hash = "GENESIS"
    running_balance = 0
    errors: list[str] = []

    for idx, row in enumerate(entries):
        if row.get("prev_entry_hash") != prev_hash:
            errors.append(f"Row {idx}: broken prev_entry_hash link.")
        signed_amt = int(row["signed_amount_inr"])
        bal_after = int(row["balance_after_inr"])
        running_balance += signed_amt
        if running_balance != bal_after:
            errors.append(f"Row {idx}: running balance {running_balance} != balance_after {bal_after}.")

        expected_hash = compute_ledger_entry_hash(
            prev_hash=prev_hash,
            budget_id=str(row["budget_id"]),
            entry_type=str(row["entry_type"]),
            signed_amount_inr=signed_amt,
            balance_after_inr=bal_after,
            plan_id=row.get("plan_id"),
        )
        if row.get("entry_hash") != expected_hash:
            errors.append(f"Row {idx}: entry_hash mismatch (tamper detected).")
        prev_hash = str(row.get("entry_hash", ""))

    if entries and running_balance != int(expected_remaining_inr):
        errors.append(
            f"Reconciliation mismatch: ledger sum {running_balance} != budget remaining {expected_remaining_inr}."
        )

    return {
        "valid": len(errors) == 0,
        "entries_checked": len(entries),
        "reconciled_balance_inr": running_balance,
        "expected_remaining_inr": int(expected_remaining_inr),
        "errors": errors,
    }


def append_ledger_entry_in_tx(
    cur: Any,
    budget_id: str,
    entry_type: str,
    signed_amount_inr: int,
    balance_after_inr: int,
    plan_id: str | None = None,
    idempotency_key: str | None = None,
) -> str:
    """
    Appends one hash-chained double-entry row inside an active PostgreSQL transaction
    that already holds `SELECT ... FROM campaign_budgets WHERE id = %s FOR UPDATE`.
    """
    cur.execute(
        """
        SELECT entry_hash
        FROM public.budget_ledger_entries
        WHERE budget_id = %s
        ORDER BY entry_id DESC
        LIMIT 1;
        """,
        (budget_id,),
    )
    row = cur.fetchone()
    prev_hash = str(row[0]) if row else "GENESIS"
    entry_hash = compute_ledger_entry_hash(
        prev_hash=prev_hash,
        budget_id=budget_id,
        entry_type=entry_type,
        signed_amount_inr=signed_amount_inr,
        balance_after_inr=balance_after_inr,
        plan_id=plan_id,
    )
    cur.execute(
        """
        INSERT INTO public.budget_ledger_entries (
            budget_id, plan_id, entry_type, signed_amount_inr, balance_after_inr,
            idempotency_key, prev_entry_hash, entry_hash
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
        """,
        (
            budget_id,
            plan_id,
            entry_type,
            int(signed_amount_inr),
            int(balance_after_inr),
            idempotency_key,
            prev_hash,
            entry_hash,
        ),
    )
    return entry_hash
