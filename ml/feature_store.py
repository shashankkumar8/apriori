"""
Apriori L2 Point-in-Time Causal Feature Store (Single Train-Serve Contract).

- Connects STRICTLY via DB_ML_RO_DSN (physically blocked from audit_leaky).
- Enforces delayed-feedback maturation embargo: published_at <= cutoff - 14d.
- Computes format-normalized (short vs long) rolling medians/MADs, EWMA 3/7/15,
  upload cadence, sponsored-post decay delta, 60-day ad-fatigue density,
  180-day unprompted organic niche affinity, and semantic SVD-16 embeddings.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import psycopg
import yaml
from dotenv import load_dotenv
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

FEATURE_SCHEMA_VER = "v1.0.0"
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
TIME_CONFIG_PATH = ROOT / "config" / "time_windows.yaml"
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"

NICHE_KEYWORDS: dict[str, re.Pattern[str]] = {
    "skincare_beauty": re.compile(r"(sunscreen|spf|skincare|serum|acne|dermat|cleanser|moistur)", re.I),
    "college_lifestyle": re.compile(r"(hostel|college|campus|student|exam|fest|dorm|budget)", re.I),
    "tech_gadgets": re.compile(r"(laptop|coding|earbuds|tech|setup|ai\s+tool|smartphone|gadget)", re.I),
    "fitness_nutrition": re.compile(r"(protein|whey|gym|workout|creatine|diet|fitness|muscle)", re.I),
    "food_beverages": re.compile(r"(snack|recipe|coffee|food|meal|drink|taste|street)", re.I),
}

CAUSAL_LOAD_SQL = """
SELECT
    post_id_hash,
    creator_alias_id,
    vertical,
    published_at,
    format_type,
    duration_sec,
    title_clean,
    tags_jsonb::text AS tags_text,
    views,
    likes,
    comments,
    comments_disabled,
    is_sponsored_cue,
    has_asci_disclosure,
    has_restricted_cue,
    embedding::text AS embedding_text,
    corpus_version
FROM public.posts_ledger
ORDER BY creator_alias_id, published_at ASC;
"""


def load_time_config() -> dict[str, Any]:
    with TIME_CONFIG_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_ml_ro_dsn() -> str:
    return os.getenv(
        "DB_ML_RO_DSN",
        "postgresql://apriori_ml_ro:apriori_ml_ro_dev@localhost:6432/apriori",
    )


def fetch_raw_posts_causal() -> pd.DataFrame:
    """Reads strictly from public.posts_ledger via apriori_ml_ro (zero access to audit_leaky)."""
    with psycopg.connect(get_ml_ro_dsn(), prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_user;")
        db_user = cur.fetchone()[0]
        if db_user != "apriori_ml_ro":
            raise RuntimeError(
                f"Security violation: feature_store expected DB role 'apriori_ml_ro', got '{db_user}'."
            )
        cur.execute(CAUSAL_LOAD_SQL)
        cols = [d.name for d in cur.description]
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=cols)
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True)
    return df


def _compute_text_svd_features(
    df: pd.DataFrame,
    train_mask: np.ndarray,
    n_components: int = 16,
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Fits text representation STRICTLY on training posts to prevent vocabulary/SVD leakage,
    then transforms all rows. Uses local sentence-transformers (all-MiniLM-L6-v2) when cached/available,
    or deterministic TF-IDF + SVD-16 cleanly on CPU.
    """
    corpus = (df["title_clean"].fillna("") + " " + df["tags_text"].fillna("")).tolist()
    use_st = os.getenv("APRIORI_USE_MINILM", "true").lower() == "true"

    if use_st and "embedding_text" in df.columns and df["embedding_text"].notna().all():
        raw_emb = np.array(
            [np.fromstring(s.strip("[]"), sep=",", dtype=np.float32) for s in df["embedding_text"]],
            dtype=np.float32,
        )
        svd = TruncatedSVD(n_components=min(n_components, raw_emb.shape[1] - 1), random_state=42)
        svd.fit(raw_emb[train_mask])
        reduced = svd.transform(raw_emb)
        return reduced.astype(np.float32), {"encoder": "pgvector_all-MiniLM-L6-v2", "svd_dim": reduced.shape[1]}

    if use_st:
        try:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
            raw_emb = model.encode(corpus, batch_size=128, show_progress_bar=False, normalize_embeddings=True)
            svd = TruncatedSVD(n_components=min(n_components, raw_emb.shape[1] - 1), random_state=42)
            svd.fit(raw_emb[train_mask])
            reduced = svd.transform(raw_emb)
            return reduced.astype(np.float32), {"encoder": "all-MiniLM-L6-v2", "svd_dim": reduced.shape[1]}
        except Exception as exc:
            print(f"[WARN] MiniLM unavailable ({exc}); falling back to causal TF-IDF + SVD-16.")

    vec = TfidfVectorizer(max_features=1200, ngram_range=(1, 2), min_df=2)
    vec.fit([corpus[i] for i in np.where(train_mask)[0]])
    tfidf = vec.transform(corpus)
    k = min(n_components, max(2, tfidf.shape[1] - 1))
    svd = TruncatedSVD(n_components=k, random_state=42)
    svd.fit(tfidf[train_mask])
    reduced = svd.transform(tfidf)
    return reduced.astype(np.float32), {"encoder": "tfidf_svd", "svd_dim": reduced.shape[1]}


def build_causal_post_features(df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """
    Builds strictly pre-publish post-level features where every rolling stat for post t
    uses ONLY matured historical posts k < t with published_at_k <= published_at_t - 14d
    (falling back to strictly prior posts k < t within the creator's history if early).
    """
    embargo_days = int(cfg["corpus"]["maturation_embargo_days"])
    embargo_sec = embargo_days * 86400

    train_end = pd.Timestamp(cfg["splits"]["train_end_utc"])
    cal_end = pd.Timestamp(cfg["splits"]["cal_end_utc"])
    test_start = pd.Timestamp(cfg["splits"]["test_start_utc"])

    df = df.sort_values(["creator_alias_id", "published_at"]).reset_index(drop=True)
    df["log_views"] = np.log1p(df["views"].astype(float))
    df["eng_rate"] = (df["likes"].astype(float) + 2.0 * df["comments"].astype(float)) / np.maximum(df["views"].astype(float), 1.0)
    df["is_short"] = (df["format_type"] == "short").astype(int)

    df["is_organic_vertical_match"] = [
        bool((not spon) and NICHE_KEYWORDS.get(vert, re.compile("$^")).search(title or ""))
        for vert, title, spon in zip(df["vertical"], df["title_clean"], df["is_sponsored_cue"], strict=True)
    ]

    split_labels = np.full(len(df), "embargo_gap", dtype=object)
    split_labels[df["published_at"] <= train_end] = "train"
    split_labels[(df["published_at"] > train_end) & (df["published_at"] <= cal_end)] = "cal"
    split_labels[df["published_at"] >= test_start] = "test"
    df["split"] = split_labels

    train_mask = (df["split"] == "train").to_numpy()
    svd_feats, text_meta = _compute_text_svd_features(df, train_mask=train_mask, n_components=16)

    n_rows = len(df)
    feat_cols: dict[str, np.ndarray] = {
        "n_format_posts_prior": np.zeros(n_rows, dtype=np.float32),
        "n_creator_posts_prior": np.zeros(n_rows, dtype=np.float32),
        "fmt_median_log_views": np.zeros(n_rows, dtype=np.float32),
        "fmt_mad_log_views": np.zeros(n_rows, dtype=np.float32),
        "ewma3_log_views": np.zeros(n_rows, dtype=np.float32),
        "ewma7_log_views": np.zeros(n_rows, dtype=np.float32),
        "ewma15_log_views": np.zeros(n_rows, dtype=np.float32),
        "fmt_median_eng_rate": np.zeros(n_rows, dtype=np.float32),
        "days_since_prev_upload": np.full(n_rows, 14.0, dtype=np.float32),
        "creator_sponsored_ratio": np.zeros(n_rows, dtype=np.float32),
        "sponsored_vs_organic_delta": np.zeros(n_rows, dtype=np.float32),
        "sponsor_density_60d": np.zeros(n_rows, dtype=np.float32),
        "organic_niche_mentions_180d": np.zeros(n_rows, dtype=np.float32),
        "title_top_quartile_cos_sim": np.zeros(n_rows, dtype=np.float32),
    }

    # Planning rows: one per (creator, format) dated "today" (strictly from train+cal history).
    today = pd.Timestamp(cfg["corpus"]["simulated_today_utc"])
    today = today.tz_localize("UTC") if today.tzinfo is None else today
    pre = df[df["split"].isin(["train", "cal"])]
    plan_rows, plan_vecs = [], []
    for (cid, fmt), g in pre.groupby(["creator_alias_id", "format_type"], sort=True):
        row = g.iloc[-1].to_dict()
        row.update(
            post_id_hash=f"plan:{cid}:{fmt}",
            published_at=today,
            split="plan",
            title_clean="",
            tags_text="",
            is_sponsored_cue=True,
            duration_sec=float(g["duration_sec"].tail(15).median()),
        )
        plan_rows.append(row)
        plan_vecs.append(svd_feats[g.index.to_numpy()[-15:]].mean(axis=0))
    if plan_rows:
        df = pd.concat([df, pd.DataFrame(plan_rows)], ignore_index=True)
        svd_feats = np.vstack([svd_feats, np.asarray(plan_vecs, dtype=np.float32)])
        order = df.sort_values(["creator_alias_id", "published_at"], kind="stable").index.to_numpy()
        df = df.iloc[order].reset_index(drop=True)
        svd_feats = svd_feats[order]
        for col in feat_cols:
            fill = 14.0 if col == "days_since_prev_upload" else 0.0
            feat_cols[col] = np.full(len(df), fill, dtype=np.float32)
    feat_cols["recent5_mean_log_views"] = np.zeros(len(df), dtype=np.float32)
    feat_cols["recent5_median_log_views"] = np.zeros(len(df), dtype=np.float32)

    train_df = df[df["split"] == "train"]
    global_prior_lv = float(train_df["log_views"].median()) if len(train_df) else 8.0
    vf_priors = (
        train_df.groupby(["vertical", "format_type"])["log_views"].median().to_dict()
        if len(train_df)
        else {}
    )

    splits_all = df["split"].to_numpy()
    for _creator_id, grp in df.groupby("creator_alias_id", sort=False):
        idxs = grp.index.to_numpy()
        pubs = grp["published_at"].to_numpy()
        fmts = grp["format_type"].to_numpy()
        lvs = grp["log_views"].to_numpy()
        ers = grp["eng_rate"].to_numpy()
        spons = grp["is_sponsored_cue"].to_numpy()
        org_matches = grp["is_organic_vertical_match"].to_numpy()
        vert = grp["vertical"].iloc[0]
        kinds = splits_all[idxs]

        for pos, row_idx in enumerate(idxs):
            if pos == 0:
                prior = float(vf_priors.get((vert, fmts[pos]), global_prior_lv))
                for col in (
                    "fmt_median_log_views",
                    "ewma3_log_views",
                    "ewma7_log_views",
                    "ewma15_log_views",
                    "recent5_mean_log_views",
                    "recent5_median_log_views",
                ):
                    feat_cols[col][row_idx] = prior
                feat_cols["fmt_mad_log_views"][row_idx] = 0.45
                continue

            cur_pub = pubs[pos]
            cutoff_pub = cur_pub - np.timedelta64(embargo_sec, "s")
            is_future_row = kinds[pos] in ("test", "plan", "embargo_gap")
            if is_future_row:
                cutoff_pub = min(cutoff_pub, cal_end)
            matured_mask = (pubs[:pos] <= cutoff_pub) & (kinds[:pos] != "plan")
            if not np.any(matured_mask):
                if is_future_row:
                    prior = float(vf_priors.get((vert, fmts[pos]), global_prior_lv))
                    for col in (
                        "fmt_median_log_views",
                        "ewma3_log_views",
                        "ewma7_log_views",
                        "ewma15_log_views",
                        "recent5_mean_log_views",
                        "recent5_median_log_views",
                    ):
                        feat_cols[col][row_idx] = prior
                    feat_cols["fmt_mad_log_views"][row_idx] = 0.45
                    continue
                matured_mask = kinds[:pos] != "plan"

            hist_lvs = lvs[:pos][matured_mask]
            hist_ers = ers[:pos][matured_mask]
            hist_fmts = fmts[:pos][matured_mask]
            hist_spons = spons[:pos][matured_mask]
            hist_pubs = pubs[:pos][matured_mask]
            hist_org = org_matches[:pos][matured_mask]
            hist_idxs = idxs[:pos][matured_mask]

            # Causal median inter-upload gap over matured history (eliminates train/test skew!)
            if len(hist_pubs) >= 2:
                gaps_days = np.diff(hist_pubs) / np.timedelta64(1, "D")
                feat_cols["days_since_prev_upload"][row_idx] = float(
                    np.clip(np.median(gaps_days), 0.5, 60.0)
                )
            else:
                feat_cols["days_since_prev_upload"][row_idx] = 14.0

            feat_cols["n_creator_posts_prior"][row_idx] = float(len(hist_lvs))
            feat_cols["creator_sponsored_ratio"][row_idx] = float(np.mean(hist_spons))

            win60 = hist_pubs >= (cur_pub - np.timedelta64(60, "D"))
            win180 = hist_pubs >= (cur_pub - np.timedelta64(180, "D"))
            feat_cols["sponsor_density_60d"][row_idx] = float(np.mean(hist_spons[win60])) if np.any(win60) else 0.0
            feat_cols["organic_niche_mentions_180d"][row_idx] = float(np.sum(hist_org[win180]))

            if np.any(hist_spons) and np.any(~hist_spons):
                feat_cols["sponsored_vs_organic_delta"][row_idx] = float(
                    np.median(hist_lvs[hist_spons]) - np.median(hist_lvs[~hist_spons])
                )

            fmt_mask = hist_fmts == fmts[pos]
            fmt_lvs = hist_lvs[fmt_mask]
            fmt_ers = hist_ers[fmt_mask]
            feat_cols["n_format_posts_prior"][row_idx] = float(len(fmt_lvs))

            if len(fmt_lvs) > 0:
                feat_cols["recent5_mean_log_views"][row_idx] = float(
                    np.log1p(np.expm1(fmt_lvs[-5:]).mean())
                )
                feat_cols["recent5_median_log_views"][row_idx] = float(np.median(fmt_lvs[-5:]))
                med_lv = float(np.median(fmt_lvs))
                mad_lv = float(np.median(np.abs(fmt_lvs - med_lv)))
                feat_cols["fmt_median_log_views"][row_idx] = med_lv
                feat_cols["fmt_mad_log_views"][row_idx] = mad_lv
                feat_cols["fmt_median_eng_rate"][row_idx] = float(np.median(fmt_ers))
                feat_cols["ewma3_log_views"][row_idx] = float(pd.Series(fmt_lvs).ewm(span=3).mean().iloc[-1])
                feat_cols["ewma7_log_views"][row_idx] = float(pd.Series(fmt_lvs).ewm(span=7).mean().iloc[-1])
                feat_cols["ewma15_log_views"][row_idx] = float(pd.Series(fmt_lvs).ewm(span=15).mean().iloc[-1])
            else:
                prior = float(vf_priors.get((vert, fmts[pos]), global_prior_lv))
                feat_cols["recent5_mean_log_views"][row_idx] = prior
                feat_cols["recent5_median_log_views"][row_idx] = prior
                feat_cols["fmt_median_log_views"][row_idx] = prior
                feat_cols["fmt_mad_log_views"][row_idx] = 0.45
                feat_cols["fmt_median_eng_rate"][row_idx] = float(np.median(hist_ers))
                feat_cols["ewma3_log_views"][row_idx] = prior
                feat_cols["ewma7_log_views"][row_idx] = prior
                feat_cols["ewma15_log_views"][row_idx] = prior

            if len(hist_idxs) >= 4:
                q75 = np.quantile(hist_lvs, 0.75)
                top_idxs = hist_idxs[hist_lvs >= q75]
                centroid = np.mean(svd_feats[top_idxs], axis=0)
                cur_vec = svd_feats[row_idx]
                denom = float(np.linalg.norm(centroid) * np.linalg.norm(cur_vec))
                feat_cols["title_top_quartile_cos_sim"][row_idx] = (
                    float(np.dot(centroid, cur_vec) / denom) if denom > 1e-8 else 0.0
                )

    for col_name, arr in feat_cols.items():
        df[col_name] = arr

    df["ewma3_delta"] = df["ewma3_log_views"] - df["fmt_median_log_views"]
    df["ewma7_delta"] = df["ewma7_log_views"] - df["fmt_median_log_views"]
    df["ewma15_delta"] = df["ewma15_log_views"] - df["fmt_median_log_views"]
    df["log_duration_sec"] = np.log1p(np.maximum(df["duration_sec"].astype(np.float32), 0.0))
    df["publish_dow"] = df["published_at"].dt.dayofweek.astype(np.float32)

    for j in range(svd_feats.shape[1]):
        df[f"svd_{j:02d}"] = svd_feats[:, j]

    df["target_log_lift"] = df["log_views"] - df["fmt_median_log_views"]
    df["feature_schema_ver"] = FEATURE_SCHEMA_VER
    df["text_encoder"] = text_meta["encoder"]
    return df


def main() -> None:
    cfg = load_time_config()
    raw_df = fetch_raw_posts_causal()
    feat_df = build_causal_post_features(raw_df, cfg)

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = ARTIFACTS_DIR / "feature_snapshots.parquet"
    if "embedding_text" in feat_df.columns:
        feat_df = feat_df.drop(columns=["embedding_text"])
    feat_df.to_parquet(out_path, index=False)

    counts = feat_df["split"].value_counts().to_dict()
    print(
        f"[OK] Feature store ({FEATURE_SCHEMA_VER}) built {len(feat_df)} rows -> {out_path} "
        f"| splits={counts} | encoder={feat_df['text_encoder'].iloc[0]}"
    )


if __name__ == "__main__":
    main()
