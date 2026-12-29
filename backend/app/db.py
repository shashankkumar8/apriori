"""
Apriori PostgreSQL 16 + PgBouncer Data Access Layer (Zero N+1 & Prepared-Statement Safe).

Guard: PgBouncer transaction pooling collides with driver prepared-statement caches.
Every psycopg3 connection disables server-side prepared statements (`prepare_threshold=None`).
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

import psycopg
import yaml
from dotenv import load_dotenv
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
TIME_CONFIG_PATH = ROOT / "config" / "time_windows.yaml"


def get_app_dsn() -> str:
    return os.getenv(
        "DB_APP_DSN", "postgresql://apriori_app:apriori_app_dev@localhost:6432/apriori"
    )


def get_admin_dsn() -> str:
    return os.getenv(
        "DB_ADMIN_DSN", "postgresql://apriori_admin:apriori_admin_dev@localhost:6432/apriori"
    )


class QueryBudgetCounter:
    """Lightweight SQL counter enforcing <= 4 SQL queries per /api/plan request (Zero N+1 CI gate)."""

    def __init__(self) -> None:
        self.count = 0
        self.statements: list[str] = []

    def record(self, sql: str) -> None:
        self.count += 1
        self.statements.append(sql.strip().splitlines()[0][:80])


_pools: dict[str, ConnectionPool] = {}
_pool_lock = threading.Lock()


def _pool(dsn: str) -> ConnectionPool:
    with _pool_lock:
        if dsn not in _pools:
            _pools[dsn] = ConnectionPool(
                dsn,
                min_size=1,
                max_size=int(os.getenv("DB_POOL_MAX", "10")),
                timeout=5,
                kwargs={"prepare_threshold": None},
                check=ConnectionPool.check_connection,
                open=True,
            )
        return _pools[dsn]


def close_pools() -> None:
    """Closes all open psycopg3 connection pools cleanly during FastAPI lifespan shutdown."""
    with _pool_lock:
        pools = list(_pools.values())
        _pools.clear()
    for p in pools:
        with suppress(Exception):
            p.close()


@contextmanager
def app_connection(dsn: str | None = None) -> Iterator[psycopg.Connection[Any]]:
    pool = _pool(dsn or get_app_dsn())
    conn = pool.getconn()
    try:
        yield conn
    finally:
        with suppress(Exception):
            conn.rollback()  # no-op after commit; never leak an open transaction
        pool.putconn(conn)


_JSON_CACHE: dict[Path, tuple[int, Any]] = {}


def load_json_cached(path: Path) -> Any:
    """mtime_ns-keyed in-memory JSON cache: zero disk re-parsing on hot requests, auto-reloads on retrain."""
    mtime_ns = path.stat().st_mtime_ns
    cached = _JSON_CACHE.get(path)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    _JSON_CACHE[path] = (mtime_ns, data)
    return data


def load_candidate_pool_batched(
    counter: QueryBudgetCounter | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Hydrates all candidate creators, 3-regime simulated prices, and frozen ML/Trend/Auditor signals
    using strictly 2 batched SQL queries (zero N+1 loops) and mtime-cached JSON artifacts.
    """
    scores = load_json_cached(ARTIFACTS_DIR / "creator_intel_scores.json")
    trends = load_json_cached(ARTIFACTS_DIR / "trend_signals.json")["vertical_trends"]
    audits = load_json_cached(ARTIFACTS_DIR / "auditor_signals.json")
    manifest = load_json_cached(ARTIFACTS_DIR / "model_manifest.json")

    with app_connection() as conn, conn.cursor() as cur:
        q1 = """
        SELECT creator_alias_id, current_subscribers,
               simulated_rate_linear_inr, simulated_rate_sublinear_inr, simulated_rate_cpm_inr
        FROM audit_leaky.leaky_audit_only;
        """
        if counter:
            counter.record(q1)
        cur.execute(q1)
        rate_map = {
            r[0]: {
                "current_subscribers": int(r[1]),
                "simulated_rate_linear_inr": int(r[2]),
                "simulated_rate_sublinear_inr": int(r[3]),
                "simulated_rate_cpm_inr": int(r[4]),
            }
            for r in cur.fetchall()
        }

        q2 = """
        SELECT corpus_version, corpus_source, dataset_sha256, creator_count, post_count, fetched_at
        FROM public.corpus_metadata
        ORDER BY fetched_at DESC LIMIT 1;
        """
        if counter:
            counter.record(q2)
        cur.execute(q2)
        m = cur.fetchone()
        corpus_meta = (
            {
                "corpus_version": m[0],
                "corpus_source": m[1],
                "dataset_sha256": m[2],
                "creator_count": int(m[3]),
                "post_count": int(m[4]),
                "fetched_at": m[5].isoformat(),
                "model_artifact_sha256": manifest["model_artifact_sha256"],
                "feature_schema_ver": manifest["feature_schema_ver"],
            }
            if m
            else {
                "corpus_version": "unknown",
                "corpus_source": "unknown",
                "dataset_sha256": "unknown",
                "model_artifact_sha256": manifest["model_artifact_sha256"],
                "feature_schema_ver": manifest["feature_schema_ver"],
            }
        )

    candidates: list[dict[str, Any]] = []
    for row in scores:
        cid = row["creator_alias_id"]
        rates = rate_map.get(cid)
        if not rates:
            continue
        t_info = trends.get(row["vertical"], {})
        a_info = audits.get(cid, {})
        candidates.append(
            {
                **row,
                **rates,
                "trend_state": t_info.get("trend_state", "Steady"),
                "m_trend": float(t_info.get("m_trend", 1.0)),
                "audit_state": a_info.get("audit_state", "Consistent Pattern"),
                "gamma_audit": float(a_info.get("gamma_audit", 1.0)),
                "likes_per_comment_mad_z": float(
                    a_info.get("comments_per_like_mad_z", a_info.get("likes_per_comment_mad_z", 0.0))
                ),
                "conflict_codes": list(a_info.get("conflict_codes", [])),
                "triggers": list(a_info.get("triggers", [])),
                "verification_step": str(
                    a_info.get("verification_step", "Standard ASCI checklist.")
                ),
                "dominant_tone": str(a_info.get("dominant_tone", "educational_review")),
            }
        )

    return candidates, corpus_meta


def fetch_realized_test_outcomes(creator_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Unseals real unseen Oct-Dec 2026 test posts for the 'Fast-Forward 30 Days' reveal."""
    if not creator_ids:
        return {}
    if os.getenv("APRIORI_REPLAY") == "true":
        outcomes = load_json_cached(ROOT / "reports" / "serving.json")["outcomes"]
        return {key: outcomes[key] for key in creator_ids if key in outcomes}
    cfg = yaml.safe_load(TIME_CONFIG_PATH.read_text(encoding="utf-8"))
    test_start = cfg["splits"]["test_start_utc"]
    test_end = cfg["splits"]["test_end_utc"]

    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT creator_alias_id,
                   COUNT(*) AS n_test_posts,
                   AVG(views) AS mean_views,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY views) AS median_views,
                   AVG(likes) AS mean_likes
            FROM public.posts_ledger
            WHERE creator_alias_id = ANY(%s)
              AND published_at >= %s::timestamptz
              AND published_at <= %s::timestamptz
            GROUP BY creator_alias_id;
            """,
            (creator_ids, test_start, test_end),
        )
        return {
            r[0]: {
                "n_test_posts": int(r[1]),
                "realized_mean_views": round(float(r[2]), 1),
                "realized_median_views": round(float(r[3]), 1),
                "realized_mean_likes": round(float(r[4]), 1),
            }
            for r in cur.fetchall()
        }
