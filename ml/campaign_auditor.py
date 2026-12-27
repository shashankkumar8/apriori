"""
Apriori Agent 3 — Campaign Auditor (Non-Accusatory Integrity, Ad-Fatigue & Creative-Fit Engine).

- Unsupervised within-creator Isolation Forest + Robust Modified Z-Score (MAD) on engagement ratios.
- Creator Ad-Saturation Meter (sponsor_density_60d > 35%).
- Brief-to-Hook Creative Fit alignment (educational/review vs skit/meme tone).
- ASCI disclosure hygiene & Online Gaming Act, 2025 Sec. 6 restricted-category screening.
- Strictly non-accusatory language enforced (zero 'fake', 'bot', 'fraud', 'scam' labels).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
FEATURES_PATH = ARTIFACTS_DIR / "feature_snapshots.parquet"
OUT_PATH = ARTIFACTS_DIR / "auditor_signals.json"

BANNED_ACCUSATORY_RE = re.compile(r"\b(fake|bot|bots|fraud|scam|scammer|cheat)\b", re.I)
EDUCATIONAL_RE = re.compile(r"(review|routine|dermat|tutorial|guide|test|compare|breakdown|myth)", re.I)
ENTERTAINMENT_RE = re.compile(r"(prank|skit|meme|comedy|roast|challenge|vlog|funny)", re.I)


def assert_non_accusatory(text: str) -> str:
    if BANNED_ACCUSATORY_RE.search(text or ""):
        raise ValueError(f"Non-accusatory copy ethics violation detected: {text}")
    return text


def robust_mad_zscore(series: np.ndarray) -> np.ndarray:
    med = float(np.median(series))
    mad = float(np.median(np.abs(series - med)))
    if mad < 1e-9:
        return np.zeros_like(series, dtype=float)
    return 0.6745 * (series - med) / mad


def audit_creators(feat_df: pd.DataFrame) -> dict[str, Any]:
    """Audits all creators using strictly pre-cutoff (train + cal) matured history."""
    pre_df = feat_df[feat_df["split"].isin(["train", "cal"])].copy()
    pre_df["like_view_ratio"] = pre_df["likes"] / np.maximum(pre_df["views"].astype(float), 1.0)
    if "comments_disabled" in pre_df.columns:
        comments_enabled = (~pre_df["comments_disabled"].fillna(False).astype(bool)) & (pre_df["likes"] >= 25)
    else:
        comments_enabled = (pre_df["comments"] > 0) & (pre_df["likes"] >= 25)
    pre_df["comments_per_like"] = np.where(
        comments_enabled,
        pre_df["comments"].astype(float) / np.maximum(pre_df["likes"].astype(float), 1.0),
        np.nan,
    )

    summary_rows: list[dict[str, Any]] = []
    for cid, grp in pre_df.groupby("creator_alias_id"):
        grp = grp.sort_values("published_at")
        recent = grp.tail(15)
        cpl_valid = grp["comments_per_like"].dropna().to_numpy(dtype=float)
        lvr = grp["like_view_ratio"].to_numpy(dtype=float)

        max_recent_cpl_z = (
            float(np.max(np.abs(robust_mad_zscore(cpl_valid)[-min(8, len(cpl_valid)) :])))
            if len(cpl_valid) >= 4
            else 0.0
        )
        max_recent_lvr_z = float(np.max(np.abs(robust_mad_zscore(lvr)[-min(8, len(lvr)) :])))

        spon_60d = float(recent["sponsor_density_60d"].iloc[-1])
        spon_posts = grp[grp["is_sponsored_cue"]]
        asci_rate = float(spon_posts["has_asci_disclosure"].mean()) if len(spon_posts) > 0 else 1.0
        restricted_hits = int(grp["has_restricted_cue"].sum())

        titles = " ".join(recent["title_clean"].fillna("").tolist())
        edu_hits = len(EDUCATIONAL_RE.findall(titles))
        ent_hits = len(ENTERTAINMENT_RE.findall(titles))
        dominant_tone = "educational_review" if edu_hits >= ent_hits else "entertainment_skit"

        summary_rows.append({
            "creator_alias_id": cid,
            "vertical": grp["vertical"].iloc[0],
            "max_recent_cpl_z": max_recent_cpl_z,
            "max_recent_lvr_z": max_recent_lvr_z,
            "median_like_view_ratio": float(np.median(lvr)),
            "median_comments_per_like": float(np.median(cpl_valid)) if len(cpl_valid) else 0.0,
            "sponsor_density_60d": spon_60d,
            "asci_disclosure_rate": asci_rate,
            "restricted_hits": restricted_hits,
            "dominant_tone": dominant_tone,
        })

    sum_df = pd.DataFrame(summary_rows)
    iso_feats = sum_df[
        ["max_recent_cpl_z", "max_recent_lvr_z", "median_like_view_ratio", "median_comments_per_like"]
    ].to_numpy()
    iso = IsolationForest(contamination=0.06, random_state=42)
    iso_preds = iso.fit_predict(iso_feats)
    iso_scores = iso.decision_function(iso_feats)

    audits: dict[str, Any] = {}
    for i, row in sum_df.iterrows():
        triggers: list[str] = []
        conflict_codes: list[str] = []

        ratio_anomaly = (row["max_recent_cpl_z"] >= 3.5) or (iso_preds[i] == -1 and row["max_recent_lvr_z"] >= 2.8)
        ad_saturated = row["sponsor_density_60d"] > 0.35
        restricted_flag = row["restricted_hits"] > 0
        asci_gap = row["asci_disclosure_rate"] < 0.70

        if ratio_anomaly:
            triggers.append(
                f"Unusual comments-per-like ratio shift ({row['max_recent_cpl_z']:.1f} MAD above creator norm) — human review suggested before signing."
            )
            conflict_codes.append("ENGAGEMENT_RATIO_SHIFT")
        if ad_saturated:
            triggers.append(
                f"High recent sponsorship cadence ({row['sponsor_density_60d'] * 100:.0f}% of last 60d posts) — audience ad-fatigue check recommended."
            )
            conflict_codes.append("AD_SATURATION_CAUTION")
        if restricted_flag:
            triggers.append(
                f"Detected {row['restricted_hits']} historical post(s) with restricted money-game/high-risk promotional cues — brand-safety review required."
            )
        if asci_gap:
            triggers.append(
                f"Historical upfront disclosure cues detected on {row['asci_disclosure_rate'] * 100:.0f}% of sponsored posts — include mandatory ASCI briefing clause."
            )

        if restricted_flag:
            state = "Brand-Fit Caution"
            gamma = 0.55
            verification_step = "Confirm category compliance and historical brand-safety alignment before allocation."
        elif ratio_anomaly:
            state = "Verification Suggested"
            gamma = 0.75
            verification_step = "Request native YouTube Studio audience retention screenshot or start with a 1-post pilot cap."
        elif ad_saturated:
            state = "Verification Suggested"
            gamma = 0.85
            verification_step = "Verify category exclusivity window (14-30 days) to avoid audience ad-fatigue."
        else:
            state = "Consistent Pattern"
            gamma = 1.00
            verification_step = "Standard pre-publish ASCI disclosure checklist."

        for t in triggers:
            assert_non_accusatory(t)
        assert_non_accusatory(verification_step)

        audits[row["creator_alias_id"]] = {
            "creator_alias_id": row["creator_alias_id"],
            "vertical": row["vertical"],
            "audit_state": state,
            "gamma_audit": gamma,
            "comments_per_like_mad_z": round(float(row["max_recent_cpl_z"]), 2),
            "likes_per_view_mad_z": round(float(row["max_recent_lvr_z"]), 2),
            "isolation_score": round(float(iso_scores[i]), 4),
            "sponsor_density_60d": round(float(row["sponsor_density_60d"]), 4),
            "asci_disclosure_rate": round(float(row["asci_disclosure_rate"]), 4),
            "restricted_category_hits": int(row["restricted_hits"]),
            "dominant_tone": row["dominant_tone"],
            "conflict_codes": conflict_codes,
            "triggers": triggers,
            "verification_step": verification_step,
        }

    return audits


def main() -> None:
    if not FEATURES_PATH.exists():
        raise FileNotFoundError(f"Missing {FEATURES_PATH}. Run feature_store first.")
    df = pd.read_parquet(FEATURES_PATH)
    audits = audit_creators(df)
    OUT_PATH.write_text(json.dumps(audits, indent=2), encoding="utf-8")
    states = pd.Series([a["audit_state"] for a in audits.values()]).value_counts().to_dict()
    print(f"[OK] Campaign Auditor evaluated {len(audits)} creators -> {OUT_PATH} | states={states}")


if __name__ == "__main__":
    main()
