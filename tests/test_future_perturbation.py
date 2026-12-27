"""CI Gate 3: Future-Perturbation Invariance Proof (Zero Temporal Leakage)."""

import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
CFG = yaml.safe_load((ROOT / "config" / "time_windows.yaml").read_text(encoding="utf-8"))
ADMIN_DSN = os.getenv("DB_ADMIN_DSN", "postgresql://apriori_admin:apriori_admin_dev@localhost:6432/apriori")

CAUSAL_SQL = """
SELECT
    creator_alias_id,
    format_type,
    COUNT(*) AS n_posts,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY views) AS median_views,
    AVG(CASE WHEN is_sponsored_cue THEN 1.0 ELSE 0.0 END) AS sponsor_density
FROM public.posts_ledger
WHERE published_at <= %s::timestamptz - make_interval(days => %s)
GROUP BY creator_alias_id, format_type
ORDER BY creator_alias_id, format_type;
"""


def test_causal_features_invariant_to_extreme_future_perturbation() -> None:
    cutoff = CFG["corpus"]["simulated_today_utc"]
    embargo_days = int(CFG["corpus"]["maturation_embargo_days"])
    test_start = CFG["splits"]["test_start_utc"]

    with psycopg.connect(ADMIN_DSN, prepare_threshold=None) as conn:
        with conn.cursor() as cur:
            cur.execute(CAUSAL_SQL, (cutoff, embargo_days))
            baseline_features = cur.fetchall()
            assert len(baseline_features) > 0

            cur.execute(
                "UPDATE public.posts_ledger SET views = views * 1000000, is_sponsored_cue = TRUE WHERE published_at >= %s::timestamptz;",
                (test_start,),
            )
            assert cur.rowcount > 0

            cur.execute(CAUSAL_SQL, (cutoff, embargo_days))
            perturbed_features = cur.fetchall()

            assert baseline_features == perturbed_features, "Causal features moved when future data was perturbed!"
        conn.rollback()


def test_ml_feature_pipeline_invariant_to_future_perturbation(monkeypatch) -> None:
    """Verify Python feature store transforms (TF-IDF, SVD, EWMA, rolling stats) are zero-leakage."""
    from ml.feature_store import build_causal_post_features
    from ml.harvest_youtube import build_smoke_seed_rows

    monkeypatch.setenv("APRIORI_USE_MINILM", "false")
    posts_rows, _, _, _ = build_smoke_seed_rows(salt="perturb-test")
    cols = [
        "post_id_hash", "creator_alias_id", "vertical", "published_at", "fetched_at",
        "format_type", "duration_sec", "title_clean", "tags_text",
        "views", "likes", "comments", "comments_disabled", "is_sponsored_cue",
        "has_asci_disclosure", "has_restricted_cue", "corpus_version",
    ]
    base_df = pd.DataFrame(posts_rows[:1500], columns=cols)
    base_df["published_at"] = pd.to_datetime(base_df["published_at"], utc=True)

    pert_df = base_df.copy()
    test_start = pd.Timestamp(CFG["splits"]["test_start_utc"])
    pert_df.loc[pert_df["published_at"] >= test_start, "views"] *= 1_000_000
    pert_df.loc[pert_df["published_at"] >= test_start, "is_sponsored_cue"] = True

    feat_base = build_causal_post_features(base_df, CFG)
    feat_pert = build_causal_post_features(pert_df, CFG)

    causal_cols = [
        "n_format_posts_prior", "n_creator_posts_prior", "fmt_median_log_views",
        "fmt_mad_log_views", "ewma3_log_views", "ewma7_log_views", "ewma15_log_views",
        "ewma3_delta", "ewma7_delta", "ewma15_delta", "log_duration_sec", "publish_dow",
        "fmt_median_eng_rate", "days_since_prev_upload", "creator_sponsored_ratio",
        "sponsored_vs_organic_delta", "sponsor_density_60d", "organic_niche_mentions_180d",
        "title_top_quartile_cos_sim",
        *sorted(c for c in feat_base.columns if c.startswith("svd_")),
    ]

    test_mask = feat_base["split"] == "test"
    assert int(test_mask.sum()) > 0
    for col in causal_cols:
        np.testing.assert_allclose(
            feat_base.loc[test_mask, col].to_numpy(dtype=float),
            feat_pert.loc[test_mask, col].to_numpy(dtype=float),
            rtol=0.0,
            atol=1e-7,
            err_msg=f"Feature '{col}' leaked future test target values!",
        )
