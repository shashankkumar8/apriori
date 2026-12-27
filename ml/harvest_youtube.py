"""
Apriori Day-1 L1 Ingestion, Salted-Hash Anonymizer & 30-Day TTL Compliance CLI.

Usage:
    python -m ml.harvest_youtube --smoke-seed
    python -m ml.harvest_youtube --harvest-youtube --channels-file config/seed_channels.txt
    python -m ml.harvest_youtube --purge-expired
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TIME_CONFIG_PATH = ROOT / "config" / "time_windows.yaml"
BLOCKLIST_PATH = ROOT / ".local_blocklist.json"
PARQUET_OUT_PATH = ROOT / "data" / "frozen_fixture" / "posts_ledger.parquet"

SPONSORED_RE = re.compile(
    r"(#ad\b|#sponsored\b|#collab\b|#partnership\b|paid\s+partnership|sponsored\s+by|use\s+code|coupon\s+code|link\s+in\s+bio)",
    re.IGNORECASE,
)
ASCI_DISCLOSURE_RE = re.compile(
    r"(#ad\b|#advertisement\b|#sponsored\b|#collaboration\b|#partnership\b|#freegift\b|paid\s+partnership)",
    re.IGNORECASE,
)
RESTRICTED_RE = re.compile(
    r"(real\s+money\s+rummy|fantasy\s+cash\s+app|betting\s+app|guaranteed\s+returns\s+trading|play\s+and\s+win\s+cash)",
    re.IGNORECASE,
)
ISO_DURATION_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


def load_time_config() -> dict[str, Any]:
    import yaml

    with TIME_CONFIG_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_admin_dsn() -> str:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    return os.getenv(
        "DB_ADMIN_DSN",
        "postgresql://apriori_admin:apriori_admin_dev@localhost:6432/apriori",
    )


def salted_hash(raw_value: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}::{raw_value}".encode()).hexdigest()[:24]


def sanitize_text(text: str, raw_tokens_to_strip: list[str]) -> str:
    """Strip control chars, URLs, emails, @handles, and raw creator identifiers."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", text or "")
    cleaned = re.sub(r"https?://\S+", "[url]", cleaned)
    cleaned = re.sub(r"\b[\w\.-]+@[\w\.-]+\.\w+\b", "[email]", cleaned)
    cleaned = re.sub(r"@[A-Za-z0-9_\.]+", "[handle]", cleaned)
    for token in raw_tokens_to_strip:
        tok = (token or "").strip()
        if tok and len(tok) >= 3:
            cleaned = re.sub(re.escape(tok), "[creator]", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()[:280]


def parse_iso8601_duration(iso_dur: str) -> int:
    match = ISO_DURATION_RE.match(iso_dur or "")
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def compute_three_regime_rates(subs: int, median_views: float) -> tuple[int, int, int]:
    """
    Transparent [Simulated Rate Card] across three pricing regimes for Check #4 stress testing:
      1. Linear in followers
      2. Sublinear F^0.75 (agency bulk discount)
      3. Views-anchored CPM (INR 280 per 1,000 median views)
    """
    linear = max(18_000, min(650_000, round(float(subs) * 0.42, -3)))
    sublinear = max(18_000, min(550_000, round(15.0 * (max(float(subs), 1000.0) ** 0.75), -3)))
    cpm = max(18_000, min(550_000, round((float(median_views) / 1000.0) * 280.0, -3)))
    return int(linear), int(sublinear), int(cpm)


def compute_dataset_sha256(posts_rows: list[tuple[Any, ...]]) -> str:
    h = hashlib.sha256()
    for row in sorted(posts_rows, key=lambda r: (r[0], r[3].isoformat())):
        # Hash deterministic causal fields only (excludes mutable fetched_at timestamp)
        h.update(
            f"{row[0]}|{row[1]}|{row[2]}|{row[3].isoformat()}|{row[5]}|{row[9]}|{row[10]}|{row[11]}".encode()
        )
    return h.hexdigest()


def build_smoke_seed_rows(
    salt: str = "dev-local-salt",
    now_utc: datetime | None = None,
) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], list[str], str]:
    """
    Pure generator for the deterministic smoke corpus (180 creators x 75 posts = 13,500 rows).
    Used strictly to validate DB quarantine, partitioning, anonymization, and ML plumbing
    before spending YouTube API quota. Clearly tagged corpus_source='smoke_seed'.
    """
    rng = np.random.default_rng(42)
    now_utc = now_utc or datetime.now(UTC)
    corpus_version = "smoke_v1_20261227"

    verticals = [
        ("skincare_beauty", ["spf50 sunscreen routine", "college skincare gel", "dermatologist review", "acne serum test"]),
        ("college_lifestyle", ["hostel morning routine", "campus fest prep", "budget skincare haul", "exam week vlog"]),
        ("tech_gadgets", ["budget coding laptop", "best student earbuds", "ai tools workflow", "desk setup 2026"]),
        ("fitness_nutrition", ["whey protein review", "beginner gym diet", "hostel high protein", "creatine myth check"]),
        ("food_beverages", ["high protein snacks", "5 minute hostel recipe", "street food review", "cold coffee test"]),
    ]

    posts_rows: list[tuple[Any, ...]] = []
    leaky_rows: list[tuple[Any, ...]] = []
    raw_blocklist: list[str] = []

    start_dt = datetime(2026, 1, 10, tzinfo=UTC)
    end_dt = datetime(2026, 12, 12, tzinfo=UTC)
    span_days = (end_dt - start_dt).days

    for idx in range(1, 181):
        alias_id = f"CR-{idx:03d}"
        fake_raw_name = f"RawCreatorName_{idx:03d}_Official"
        raw_blocklist.append(fake_raw_name)

        vertical, topic_templates = verticals[(idx - 1) % len(verticals)]
        subs = round(float(10 ** rng.uniform(4.2, 6.2)))
        base_long_views = max(2_500, subs * rng.uniform(0.08, 0.35))
        base_short_views = base_long_views * rng.uniform(1.8, 4.2)
        is_anomaly_creator = idx in (17, 47, 112)

        pre_days = sorted(rng.uniform(0, 245, size=57))
        post_days = sorted(rng.uniform(265, span_days, size=18))
        day_offsets = pre_days + post_days
        creator_views: list[int] = []

        for p_idx, d_off in enumerate(day_offsets):
            pub_dt = start_dt + timedelta(days=float(d_off), minutes=int(rng.integers(0, 1440)))
            fmt = "short" if rng.random() < 0.58 else "long"
            duration = int(rng.integers(15, 59)) if fmt == "short" else int(rng.integers(240, 1100))

            topic = topic_templates[p_idx % len(topic_templates)]
            is_sponsored = bool(rng.random() < (0.42 if idx % 19 == 0 else 0.14))
            has_asci = bool(is_sponsored and rng.random() < 0.65)
            has_restricted = bool(idx == 112 and p_idx % 12 == 0)

            trend_mult = 1.28 if (vertical == "skincare_beauty" and pub_dt.month >= 8) else 1.0
            spon_mult = 0.82 if is_sponsored else 1.0
            base = base_short_views if fmt == "short" else base_long_views
            views = int(max(150, round(base * trend_mult * spon_mult * math.exp(rng.normal(0.0, 0.38)))))

            like_ratio = rng.uniform(0.03, 0.08)
            comment_ratio = rng.uniform(0.002, 0.008)
            if is_anomaly_creator and p_idx >= 50:
                like_ratio *= 4.8
                comment_ratio *= 0.12

            likes = round(float(views * like_ratio))
            comments = round(float(views * comment_ratio))
            creator_views.append(views)

            raw_title = (
                f"{topic.title()} - {'#Ad ' if has_asci else ''}"
                f"{'Paid Partnership ' if is_sponsored else ''}Ep {p_idx + 1}"
            )
            if has_restricted:
                raw_title += " real money rummy promo"
            title_clean = sanitize_text(raw_title, [fake_raw_name])
            tags = [vertical, fmt, topic.split()[0]]

            posts_rows.append((
                salted_hash(f"{fake_raw_name}:{p_idx}", salt),
                alias_id,
                vertical,
                pub_dt,
                now_utc,
                fmt,
                duration,
                title_clean,
                json.dumps(tags),
                views,
                likes,
                comments,
                False,
                is_sponsored,
                has_asci,
                has_restricted,
                corpus_version,
            ))

        lin, sublin, cpm = compute_three_regime_rates(subs, float(np.median(creator_views)))
        leaky_rows.append((
            alias_id, vertical, now_utc, subs, int(sum(creator_views) * 4),
            lin, sublin, cpm, True,
        ))

    return posts_rows, leaky_rows, raw_blocklist, corpus_version


def persist_corpus(
    posts_rows: list[tuple[Any, ...]],
    leaky_rows: list[tuple[Any, ...]],
    raw_blocklist: list[str],
    corpus_version: str,
    corpus_source: str,
) -> str:
    """Persist anonymized posts & quarantined leaky table via PgBouncer (prepare_threshold=None)."""
    import pandas as pd
    import psycopg

    dataset_sha256 = compute_dataset_sha256(posts_rows)
    dsn = get_admin_dsn()

    # Guard: PgBouncer transaction pooling requires disabling server-side prepared statements in psycopg3.
    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE public.posts_ledger, audit_leaky.leaky_audit_only;")
            cur.executemany(
                """
                INSERT INTO public.posts_ledger (
                    post_id_hash, creator_alias_id, vertical, published_at, fetched_at,
                    format_type, duration_sec, title_clean, tags_jsonb,
                    views, likes, comments, comments_disabled, is_sponsored_cue, has_asci_disclosure,
                    has_restricted_cue, corpus_version
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s::jsonb,
                    %s, %s, %s, %s, %s, %s,
                    %s, %s
                )
                ON CONFLICT (post_id_hash, published_at) DO NOTHING;
                """,
                posts_rows,
            )
            cur.executemany(
                """
                INSERT INTO audit_leaky.leaky_audit_only (
                    creator_alias_id, vertical, snapshot_scraped_at,
                    current_subscribers, total_channel_views,
                    simulated_rate_linear_inr, simulated_rate_sublinear_inr,
                    simulated_rate_cpm_inr, is_synthetic_smoke
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (creator_alias_id) DO UPDATE SET
                    current_subscribers = EXCLUDED.current_subscribers,
                    snapshot_scraped_at = EXCLUDED.snapshot_scraped_at;
                """,
                leaky_rows,
            )
            cur.execute(
                """
                INSERT INTO public.corpus_metadata (
                    corpus_version, corpus_source, dataset_sha256, creator_count, post_count, notes
                ) VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (corpus_version) DO UPDATE SET
                    dataset_sha256 = EXCLUDED.dataset_sha256,
                    creator_count = EXCLUDED.creator_count,
                    post_count = EXCLUDED.post_count,
                    fetched_at = now();
                """,
                (
                    corpus_version,
                    corpus_source,
                    dataset_sha256,
                    len(leaky_rows),
                    len(posts_rows),
                    "Anonymized corpus with salted SHA-256 IDs and quarantined subscriber snapshot.",
                ),
            )
        conn.commit()

    BLOCKLIST_PATH.write_text(json.dumps(sorted(set(raw_blocklist)), indent=2), encoding="utf-8")

    PARQUET_OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(
        posts_rows,
        columns=[
            "post_id_hash", "creator_alias_id", "vertical", "published_at", "fetched_at",
            "format_type", "duration_sec", "title_clean", "tags_jsonb",
            "views", "likes", "comments", "comments_disabled", "is_sponsored_cue", "has_asci_disclosure",
            "has_restricted_cue", "corpus_version",
        ],
    )
    df.to_parquet(PARQUET_OUT_PATH, index=False)
    print(
        f"[OK] Persisted {len(posts_rows)} posts across {len(leaky_rows)} anonymized creators "
        f"(source={corpus_source}, sha256={dataset_sha256[:12]}...)"
    )
    cfg = load_time_config()
    train_end = pd.Timestamp(cfg["splits"]["train_end_utc"])
    cal_end = pd.Timestamp(cfg["splits"]["cal_end_utc"])
    test_start = pd.Timestamp(cfg["splits"]["test_start_utc"])
    pub_ts = pd.to_datetime(df["published_at"], utc=True)
    split_s = pd.Series("embargo_gap", index=df.index)
    split_s[pub_ts <= train_end] = "train"
    split_s[(pub_ts > train_end) & (pub_ts <= cal_end)] = "cal"
    split_s[pub_ts >= test_start] = "test"
    print("     Per-(vertical, format) split counts:")
    ct = pd.crosstab([df["vertical"], df["format_type"]], split_s)
    for (vert, fmt), r in ct.iterrows():
        print(
            f"     - {vert:18s} | {fmt:5s} | "
            f"train={int(r.get('train', 0)):4d} cal={int(r.get('cal', 0)):4d} test={int(r.get('test', 0)):4d}"
        )
    return dataset_sha256


def run_smoke_seed() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    salt = os.getenv("APRIORI_SALT", "dev-local-salt")
    posts_rows, leaky_rows, raw_blocklist, corpus_version = build_smoke_seed_rows(salt=salt)
    persist_corpus(posts_rows, leaky_rows, raw_blocklist, corpus_version, "smoke_seed")


def run_youtube_harvest(channels_file: Path, max_posts_per_channel: int = 200) -> None:
    """
    Quota-efficient public YouTube Data API v3 harvester:
    - Accepts both `<vertical>,UC...` (batched 50/call, 1u) and `<vertical>,@handle` (forHandle=..., 1u/call).
    - Zero 100-unit search.list calls.
    - Paginates uploads playlist back to `splits.train_start_utc` (2026-01-01), capped at max_posts_per_channel (default 200).
    """
    import httpx
    from dotenv import load_dotenv
    from tenacity import (
        retry,
        retry_if_exception_type,
        stop_after_attempt,
        wait_exponential_jitter,
    )

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key or api_key.startswith("replace-with"):
        raise RuntimeError("Set a valid YOUTUBE_API_KEY in .env before running --harvest-youtube.")

    cfg = load_time_config()
    train_start_dt = datetime.fromisoformat(
        cfg["splits"]["train_start_utc"].replace("Z", "+00:00")
    )

    @retry(
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
        wait=wait_exponential_jitter(initial=1.0, max=16.0),
        stop=stop_after_attempt(3),
    )
    def yt_get(client: httpx.Client, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        resp = client.get(f"https://www.googleapis.com/youtube/v3/{endpoint}", params=params)
        resp.raise_for_status()
        return resp.json()

    salt = os.getenv("APRIORI_SALT", "dev-local-salt")
    now_utc = datetime.now(UTC)
    corpus_version = f"yt_v1_{now_utc.strftime('%Y%m%d')}"

    uc_entries: list[tuple[str, str]] = []
    handle_entries: list[tuple[str, str]] = []
    for line in channels_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        vertical, identifier = [p.strip() for p in line.split(",", 1)]
        if identifier.startswith("@"):
            handle_entries.append((vertical, identifier))
        else:
            uc_entries.append((vertical, identifier))

    if not uc_entries and not handle_entries:
        raise ValueError(f"No channel entries found in {channels_file}")

    posts_rows: list[tuple[Any, ...]] = []
    leaky_rows: list[tuple[Any, ...]] = []
    raw_blocklist: list[str] = []

    def _register_channel_item(item: dict[str, Any], vertical: str, ch_meta: dict[str, dict[str, Any]]) -> None:
        cid = item["id"]
        ch_meta[cid] = {
            "vertical": vertical,
            "raw_title": item["snippet"].get("title", ""),
            "custom_url": item["snippet"].get("customUrl", ""),
            "uploads_playlist": item["contentDetails"]["relatedPlaylists"]["uploads"],
            "subs": int(item["statistics"].get("subscriberCount", 0)),
            "total_views": int(item["statistics"].get("viewCount", 0)),
        }

    with httpx.Client(timeout=httpx.Timeout(connect=3.0, read=10.0, write=5.0, pool=5.0)) as client:
        ch_meta: dict[str, dict[str, Any]] = {}
        # 1. Batch-resolve UC... channel IDs (50 per 1-unit call)
        for i in range(0, len(uc_entries), 50):
            batch = uc_entries[i : i + 50]
            ids = ",".join(ch_id for _, ch_id in batch)
            data = yt_get(client, "channels", {
                "part": "snippet,contentDetails,statistics",
                "id": ids,
                "key": api_key,
            })
            vert_map = {ch_id: vert for vert, ch_id in batch}
            for item in data.get("items", []):
                _register_channel_item(item, vert_map.get(item["id"], "general"), ch_meta)

        # 2. Resolve @handle entries via 1-unit channels.list(forHandle=...) — zero search.list calls
        for vert, handle in handle_entries:
            normalized = handle.lstrip("@")
            data = yt_get(client, "channels", {
                "part": "snippet,contentDetails,statistics",
                "forHandle": normalized,
                "key": api_key,
            })
            items = data.get("items", [])
            if items:
                _register_channel_item(items[0], vert, ch_meta)
            else:
                print(f"[WARN] Could not resolve handle @{normalized} ({vert})")

        for idx, (cid, meta) in enumerate(ch_meta.items(), start=1):
            alias_id = f"CR-{idx:03d}"
            raw_tokens = [
                tok
                for tok in (meta["raw_title"].strip(), meta["custom_url"].lstrip("@").strip(), cid.strip())
                if tok
            ]
            raw_blocklist.extend(raw_tokens)

            video_ids: list[str] = []
            next_token: str | None = None
            reached_train_start = False
            while len(video_ids) < max_posts_per_channel and not reached_train_start:
                pl_params: dict[str, Any] = {
                    "part": "contentDetails",
                    "playlistId": meta["uploads_playlist"],
                    "maxResults": min(50, max_posts_per_channel - len(video_ids)),
                    "key": api_key,
                }
                if next_token:
                    pl_params["pageToken"] = next_token
                pl_data = yt_get(client, "playlistItems", pl_params)
                for item in pl_data.get("items", []):
                    cd = item.get("contentDetails", {})
                    pub_raw = cd.get("videoPublishedAt")
                    if pub_raw:
                        item_pub = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                        if item_pub < train_start_dt:
                            reached_train_start = True
                            continue
                    video_ids.append(cd["videoId"])
                next_token = pl_data.get("nextPageToken")
                if not next_token:
                    break

            creator_views: list[int] = []
            for j in range(0, len(video_ids), 50):
                vid_batch = video_ids[j : j + 50]
                v_data = yt_get(client, "videos", {
                    "part": "snippet,contentDetails,statistics",
                    "id": ",".join(vid_batch),
                    "key": api_key,
                })
                for v in v_data.get("items", []):
                    snip = v.get("snippet", {})
                    stats = v.get("statistics", {})
                    pub_dt = datetime.fromisoformat(snip["publishedAt"].replace("Z", "+00:00"))
                    dur_sec = parse_iso8601_duration(v.get("contentDetails", {}).get("duration", ""))
                    fmt = "short" if dur_sec <= 62 else "long"

                    raw_text = f"{snip.get('title', '')} {snip.get('description', '')[:500]}"
                    is_sponsored = bool(SPONSORED_RE.search(raw_text))
                    has_asci = bool(ASCI_DISCLOSURE_RE.search(raw_text))
                    has_restricted = bool(RESTRICTED_RE.search(raw_text))

                    views = int(stats.get("viewCount", 0))
                    likes = int(stats.get("likeCount", 0))
                    comments_disabled = "commentCount" not in stats
                    comments = 0 if comments_disabled else int(stats.get("commentCount", 0))
                    creator_views.append(views)

                    clean_title = sanitize_text(snip.get("title", ""), raw_tokens)
                    clean_tags = [sanitize_text(t, raw_tokens) for t in snip.get("tags", [])[:12]]

                    posts_rows.append((
                        salted_hash(v["id"], salt),
                        alias_id,
                        meta["vertical"],
                        pub_dt,
                        now_utc,
                        fmt,
                        dur_sec,
                        clean_title,
                        json.dumps(clean_tags),
                        views,
                        likes,
                        comments,
                        comments_disabled,
                        is_sponsored,
                        has_asci,
                        has_restricted,
                        corpus_version,
                    ))

            if creator_views:
                lin, sublin, cpm = compute_three_regime_rates(meta["subs"], float(np.median(creator_views)))
                leaky_rows.append((
                    alias_id, meta["vertical"], now_utc, meta["subs"], meta["total_views"],
                    lin, sublin, cpm, False,
                ))

    persist_corpus(posts_rows, leaky_rows, raw_blocklist, corpus_version, "youtube_api_v3")


def run_ttl_purge() -> int:
    """
    Enforces YouTube API Services Developer Policies Sec. III.E.4:
    Deletes raw API rows older than api_ttl_days (30d) while preserving plan_revisions & brand_memory.
    """
    import psycopg

    cfg = load_time_config()
    ttl_days = int(cfg["corpus"]["api_ttl_days"])
    with psycopg.connect(get_admin_dsn(), prepare_threshold=None) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM public.posts_ledger WHERE fetched_at < now() - make_interval(days => %s);",
                (ttl_days,),
            )
            deleted = cur.rowcount
        conn.commit()
    print(f"[TTL PURGE] Deleted {deleted} expired post rows older than {ttl_days} days.")
    return deleted


def main() -> None:
    parser = argparse.ArgumentParser(description="Apriori L1 Ingestion & TTL CLI")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--smoke-seed", action="store_true", help="Load deterministic 13.5k smoke corpus")
    group.add_argument("--harvest-youtube", action="store_true", help="Harvest public YouTube API v3 data")
    group.add_argument("--purge-expired", action="store_true", help="Purge rows older than 30-day API TTL")
    parser.add_argument("--channels-file", type=Path, default=ROOT / "config" / "seed_channels.txt")
    args = parser.parse_args()

    if args.smoke_seed:
        run_smoke_seed()
    elif args.harvest_youtube:
        run_youtube_harvest(args.channels_file)
    elif args.purge_expired:
        run_ttl_purge()


if __name__ == "__main__":
    main()
