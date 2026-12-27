"""CI Gate 2: Creator Anonymization & PII Hygiene Lint across Postgres and Parquet."""

import json
import os
import re
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
BLOCKLIST_PATH = ROOT / ".local_blocklist.json"
PARQUET_PATH = ROOT / "data" / "frozen_fixture" / "posts_ledger.parquet"
ML_RO_DSN = os.getenv("DB_ML_RO_DSN", "postgresql://apriori_ml_ro:apriori_ml_ro_dev@localhost:6432/apriori")
APP_DSN = os.getenv("DB_APP_DSN", "postgresql://apriori_app:apriori_app_dev@localhost:6432/apriori")

ALIAS_RE = re.compile(r"^CR-\d{3,}$")
HEX_HASH_RE = re.compile(r"^[0-9a-f]{16,}$")
EMAIL_RE = re.compile(r"\b[\w\.-]+@[\w\.-]+\.\w+\b")


def test_all_creator_ids_strictly_aliased_and_blocklist_absent() -> None:
    assert BLOCKLIST_PATH.exists(), "Missing .local_blocklist.json - run harvest_youtube.py first."
    blocklist = [tok.lower() for tok in json.loads(BLOCKLIST_PATH.read_text(encoding="utf-8")) if len(tok) >= 3]

    with psycopg.connect(ML_RO_DSN, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute("SELECT DISTINCT creator_alias_id FROM public.posts_ledger;")
        aliases = [r[0] for r in cur.fetchall()]
        assert len(aliases) >= 50
        for alias in aliases:
            assert ALIAS_RE.match(alias), f"Un-anonymized creator_alias_id detected: {alias}"

        cur.execute("SELECT title_clean, tags_jsonb::text FROM public.posts_ledger;")
        for title, tags_text in cur.fetchall():
            haystack = f"{title} {tags_text}".lower()
            assert not EMAIL_RE.search(haystack), f"Email leaked in post metadata: {title}"
            for banned in blocklist:
                assert banned not in haystack, f"Raw creator identity '{banned}' leaked into title/tags!"


def test_parquet_offline_fixture_clean() -> None:
    assert PARQUET_PATH.exists(), "Frozen Parquet replay bundle not found."
    df = pd.read_parquet(PARQUET_PATH)
    assert df["creator_alias_id"].str.match(ALIAS_RE).all()


def test_post_id_hashes_and_leaky_audit_aliases_valid() -> None:
    with psycopg.connect(ML_RO_DSN, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute("SELECT post_id_hash FROM public.posts_ledger;")
        hashes = [r[0] for r in cur.fetchall()]
        assert hashes
        for h in hashes:
            assert HEX_HASH_RE.match(h), f"Non-hashed or too-short post_id_hash detected: {h}"

    with psycopg.connect(APP_DSN, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute("SELECT creator_alias_id FROM audit_leaky.leaky_audit_only;")
        leaky_aliases = [r[0] for r in cur.fetchall()]
        assert len(leaky_aliases) >= 50
        for alias in leaky_aliases:
            assert ALIAS_RE.match(alias), f"Un-anonymized alias in audit_leaky: {alias}"
