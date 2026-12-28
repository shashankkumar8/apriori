"""Verification Gates for Uber/Zomato/Swiggy Production Patterns: Bulkheads, Adaptive Limiter, Kill Switches & Double-Entry Ledger."""

from __future__ import annotations

import threading

import pytest

from backend.app.ledger import compute_ledger_entry_hash, verify_ledger_chain
from backend.app.resilience import (
    AdaptiveConcurrencyLimiter,
    BulkheadPool,
    BulkheadRejectedError,
    FeatureFlagStore,
    classify_route_priority,
)


def test_route_priority_classification() -> None:
    assert classify_route_priority("/healthz") == "P0"
    assert classify_route_priority("/api/plan/approve") == "P0"
    assert classify_route_priority("/api/plan") == "P1"
    assert classify_route_priority("/api/plan/reveal-outcomes/PLN-1") == "P2"
    assert classify_route_priority("/api/trust/drift") == "P2"


def test_bulkhead_isolates_saturation_and_counts_rejections() -> None:
    pool = BulkheadPool("milp_cpu", max_concurrent=1, acquire_timeout_sec=0.02)
    entered = threading.Event()
    release_ev = threading.Event()

    def _holder() -> None:
        with pool.acquire():
            entered.set()
            release_ev.wait(timeout=2.0)

    t = threading.Thread(target=_holder)
    t.start()
    assert entered.wait(timeout=1.0)

    with pytest.raises(BulkheadRejectedError), pool.acquire():
        pass

    release_ev.set()
    t.join(timeout=2.0)

    snap = pool.snapshot()
    assert snap["active"] == 0
    assert snap["rejected_total"] == 1


def test_adaptive_concurrency_limiter_sheds_p2_before_p0_and_adapts() -> None:
    lim = AdaptiveConcurrencyLimiter(
        initial_limit=10, min_limit=4, max_limit=20, target_latency_ms=200.0
    )

    # Occupy 7 slots (70% of limit=10): P2 must shed, P1 and P0 still admitted!
    for _ in range(7):
        assert lim.try_admit("P1").allowed is True
    assert lim.try_admit("P2").allowed is False
    assert lim.try_admit("P1").allowed is True
    assert lim.try_admit("P0").allowed is True

    # Release all 9 slots with high overload latency (600ms > 1.25 * 200ms) -> limit shrinks multiplicatively
    for _ in range(9):
        lim.release(latency_ms=600.0)
    assert lim.snapshot()["dynamic_limit"] < 10

    # Release 16 fast requests (40ms <= 200ms) -> limit recovers additively
    shrunk = lim.snapshot()["dynamic_limit"]
    for _ in range(16):
        d = lim.try_admit("P1")
        assert d.allowed is True
        lim.release(latency_ms=40.0)
    assert lim.snapshot()["dynamic_limit"] > shrunk


def test_runtime_feature_flags_kill_switch_survives_redis_outage() -> None:
    class DownRedis:
        def get(self, _k: str):
            raise ConnectionError("redis down")

        def set(self, _k: str, _v: str):
            raise ConnectionError("redis down")

    flags = FeatureFlagStore(redis_client=DownRedis())
    assert flags.is_enabled("llm_narration") is True
    flags.set_flag("llm_narration", False)
    assert flags.is_enabled("llm_narration") is False
    with pytest.raises(KeyError):
        flags.set_flag("non_existent_flag", True)


def test_double_entry_ledger_reconciliation_and_tamper_detection() -> None:
    h0 = compute_ledger_entry_hash("GENESIS", "B-1", "CREDIT_INIT", 1_000_000, 1_000_000, None)
    h1 = compute_ledger_entry_hash(h0, "B-1", "DEBIT_COMMIT", -400_000, 600_000, "PLN-1")
    h2 = compute_ledger_entry_hash(h1, "B-1", "DEBIT_COMMIT", -150_000, 450_000, "PLN-2")

    entries = [
        {"budget_id": "B-1", "plan_id": None, "entry_type": "CREDIT_INIT", "signed_amount_inr": 1_000_000, "balance_after_inr": 1_000_000, "prev_entry_hash": "GENESIS", "entry_hash": h0},
        {"budget_id": "B-1", "plan_id": "PLN-1", "entry_type": "DEBIT_COMMIT", "signed_amount_inr": -400_000, "balance_after_inr": 600_000, "prev_entry_hash": h0, "entry_hash": h1},
        {"budget_id": "B-1", "plan_id": "PLN-2", "entry_type": "DEBIT_COMMIT", "signed_amount_inr": -150_000, "balance_after_inr": 450_000, "prev_entry_hash": h1, "entry_hash": h2},
    ]

    ok = verify_ledger_chain(entries, expected_remaining_inr=450_000)
    assert ok["valid"] is True and ok["reconciled_balance_inr"] == 450_000

    # Tamper INR 1 in entry 1 -> verifier must catch both running balance AND hash tamper
    tampered = [dict(e) for e in entries]
    tampered[1]["signed_amount_inr"] = -399_999
    bad = verify_ledger_chain(tampered, expected_remaining_inr=450_000)
    assert bad["valid"] is False and len(bad["errors"]) >= 2
