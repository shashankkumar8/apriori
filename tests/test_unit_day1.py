"""Offline Day-1 Unit Gates (runs without Docker to verify core logic & temporal invariants)."""

from collections import Counter
from datetime import UTC, datetime

from ml.harvest_youtube import (
    build_smoke_seed_rows,
    compute_dataset_sha256,
    compute_three_regime_rates,
    parse_iso8601_duration,
    sanitize_text,
)


def test_parse_iso8601_duration() -> None:
    assert parse_iso8601_duration("PT45S") == 45
    assert parse_iso8601_duration("PT1M2S") == 62
    assert parse_iso8601_duration("PT1H2M3S") == 3723
    assert parse_iso8601_duration("") == 0


def test_sanitize_text_strips_pii_and_creator_tokens() -> None:
    raw = "Check https://example.com email me@brand.in @MyHandle by CreatorAlpha\x00 now!"
    clean = sanitize_text(raw, ["CreatorAlpha"])
    assert "https://" not in clean
    assert "me@brand.in" not in clean
    assert "@MyHandle" not in clean
    assert "creatoralpha" not in clean.lower()
    assert "\x00" not in clean


def test_three_regime_rates_bounded_and_positive() -> None:
    lin, sublin, cpm = compute_three_regime_rates(subs=250_000, median_views=85_000.0)
    assert 18_000 <= lin <= 650_000
    assert 18_000 <= sublin <= 550_000
    assert 18_000 <= cpm <= 550_000


def test_smoke_seed_determinism_and_slice_minimums() -> None:
    fixed_now = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
    posts_a, leaky_a, blocklist_a, _ = build_smoke_seed_rows(salt="test-salt", now_utc=fixed_now)
    posts_b, _, _, _ = build_smoke_seed_rows(salt="test-salt", now_utc=fixed_now)

    assert len(posts_a) == 13_500
    assert len(leaky_a) == 180
    assert len(blocklist_a) == 180
    assert compute_dataset_sha256(posts_a) == compute_dataset_sha256(posts_b)

    test_start = datetime(2026, 10, 1, 0, 0, tzinfo=UTC)
    slice_counts = Counter((row[2], row[5]) for row in posts_a if row[3] >= test_start)
    assert len(slice_counts) == 10
    for key, count in slice_counts.items():
        assert count >= 30, f"Slice {key} has only {count} < 30 test posts"

    banned_lower = {b.lower() for b in blocklist_a}
    for row in posts_a:
        title_l = row[7].lower()
        for b in banned_lower:
            assert b not in title_l
