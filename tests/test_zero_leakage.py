"""CI Gate 1: Database-Enforced Anti-Leakage, Partition Pruning, Slice Minimums & 30-Day TTL."""

import os
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest
import redis
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
CFG = yaml.safe_load((ROOT / "config" / "time_windows.yaml").read_text(encoding="utf-8"))

ADMIN_DSN = os.getenv("DB_ADMIN_DSN", "postgresql://apriori_admin:apriori_admin_dev@localhost:6432/apriori")
ML_RO_DSN = os.getenv("DB_ML_RO_DSN", "postgresql://apriori_ml_ro:apriori_ml_ro_dev@localhost:6432/apriori")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")


def test_ml_role_cannot_query_leaky_audit_schema() -> None:
    """Physical DB permission quarantine: ML training role must fail on audit_leaky."""
    with (
        psycopg.connect(ML_RO_DSN, prepare_threshold=None) as conn,
        conn.cursor() as cur,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        cur.execute("SELECT current_subscribers FROM audit_leaky.leaky_audit_only LIMIT 1;")


def test_embargo_and_minimum_slice_counts() -> None:
    """Enforce 14-day delayed-feedback embargo and MIN_SLICE_POSTS >= 30 across eval slices."""
    today = datetime.fromisoformat(CFG["corpus"]["simulated_today_utc"].replace("Z", "+00:00"))
    embargo = timedelta(days=int(CFG["corpus"]["maturation_embargo_days"]))
    cal_end = datetime.fromisoformat(CFG["splits"]["cal_end_utc"].replace("Z", "+00:00"))
    test_start = datetime.fromisoformat(CFG["splits"]["test_start_utc"].replace("Z", "+00:00"))
    min_slice = int(CFG["quality_gates"]["min_slice_posts"])

    assert cal_end + embargo <= today, "Calibration window violates 14-day maturation embargo."

    with psycopg.connect(ML_RO_DSN, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT vertical, format_type, COUNT(*)
            FROM public.posts_ledger
            WHERE published_at >= %s::timestamptz
            GROUP BY vertical, format_type;
            """,
            (test_start,),
        )
        slices = cur.fetchall()
        assert len(slices) >= 6, "Expected test posts across multiple verticals and formats."
        for vertical, fmt, count in slices:
            assert count >= min_slice, f"LOW_SAMPLE_SLICE: ({vertical}, {fmt}) has only {count} < {min_slice} posts."


def test_ml_role_cannot_delete_from_posts_ledger() -> None:
    """Physical DB read-only guard: ML training role must fail on write attempts."""
    with (
        psycopg.connect(ML_RO_DSN, prepare_threshold=None) as conn,
        conn.cursor() as cur,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        cur.execute("DELETE FROM public.posts_ledger WHERE false;")


def test_redis_python_round_trip() -> None:
    """Verify Redis connectivity and SET/GET/DELETE round-trip via Python redis client."""
    client = redis.Redis.from_url(REDIS_URL, socket_connect_timeout=3, socket_timeout=3, decode_responses=True)
    assert client.ping() is True
    test_key = "apriori:ci:healthcheck"
    client.set(test_key, "ok", ex=30)
    assert client.get(test_key) == "ok"
    client.delete(test_key)


def test_postgres_range_partition_pruning() -> None:
    """Verify PostgreSQL physically prunes past, future, and default partitions on bounded causal queries."""
    train_start = CFG["splits"]["train_start_utc"]
    cal_end = CFG["splits"]["cal_end_utc"]
    with psycopg.connect(ML_RO_DSN, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute(
            "EXPLAIN SELECT COUNT(*) FROM public.posts_ledger WHERE published_at >= %s::timestamptz AND published_at <= %s::timestamptz;",
            (train_start, cal_end),
        )
        plan_text = "\n".join(row[0] for row in cur.fetchall())
        for pruned_part in ("posts_2025_h2", "posts_2026_q4", "posts_default"):
            assert pruned_part not in plan_text, f"Partition {pruned_part} was not pruned:\n{plan_text}"


def test_ttl_purge_preserves_plan_revisions() -> None:
    """Deleting expired API rows (>30d) must never break historical plan_revisions."""
    with psycopg.connect(ADMIN_DSN, prepare_threshold=None) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.plan_revisions (
                    id, budget_id, allocated_inr, status, constraints_json, plan_artifact_json,
                    dataset_sha256, feature_schema_ver, model_artifact_sha256, plan_hash, firewall_verdict
                ) VALUES (
                    'REV-TTL-TEST', 'BUDGET-DEMO-10L', 500000, 'DRAFT', '{}'::jsonb, '{}'::jsonb,
                    'sha_test', 'v1.0.0', 'model_test', 'plan_test', 'BYPASSED'
                );
                """
            )
            cur.execute("UPDATE public.posts_ledger SET fetched_at = now() - interval '35 days' WHERE creator_alias_id = 'CR-001';")
            cur.execute("DELETE FROM public.posts_ledger WHERE fetched_at < now() - interval '30 days';")
            assert cur.rowcount > 0
            cur.execute("SELECT COUNT(*) FROM public.plan_revisions WHERE id = 'REV-TTL-TEST';")
            assert cur.fetchone()[0] == 1
        conn.rollback()
