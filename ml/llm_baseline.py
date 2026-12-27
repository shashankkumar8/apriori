"""Check 2b: a language model guesses from the same pre-publish facts. Raw replies are saved."""

from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.app.brief import DEFAULT_MODEL

FIELDS = [
    "vertical", "format_type", "duration_sec", "title_clean", "is_sponsored_cue",
    "n_format_posts_prior", "fmt_median_log_views", "ewma3_log_views", "ewma15_log_views",
    "recent5_mean_log_views", "days_since_prev_upload",
]


def run_llm_baseline(test_df: pd.DataFrame, ml_lift: np.ndarray, out_dir: Path, n: int = 200) -> dict[str, Any]:
    key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL_ID", DEFAULT_MODEL)
    if not key:
        return {"status": "NOT_RUN", "model": model, "note": "No LLM_API_KEY. No numbers are reported."}

    sample = test_df.assign(ml_lift=ml_lift).sample(min(n, len(test_df)), random_state=42)
    cache = out_dir / "llm_baseline_raw.jsonl"
    done: dict[str, float] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["model"] == model:
                done[row["post"]] = row["views"]

    with cache.open("a", encoding="utf-8") as fh:
        for rec in sample.to_dict("records"):
            post = str(rec["post_id_hash"])
            if post in done:
                continue
            prompt = (
                "Predict the views this YouTube post will reach. Log fields are ln(1+views). "
                'Reply JSON {"views": <integer>}. Data only:\n'
                + json.dumps({k: rec[k] for k in FIELDS}, default=float)
            )
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                                 "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}).encode(),
                headers={"Content-Type": "application/json", "x-goog-api-key": key},
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as res:
                    text = json.load(res)["candidates"][0]["content"]["parts"][0]["text"]
                views = float(json.loads(text)["views"])
            except Exception as exc:
                print(f"[WARN] LLM baseline call failed: {type(exc).__name__}")
                time.sleep(2)
                continue
            done[post] = views
            fh.write(json.dumps({"model": model, "post": post, "views": views, "raw": text}) + "\n")

    got = sample[sample["post_id_hash"].astype(str).isin(done)]
    if len(got) == 0:
        return {"status": "FAILED", "model": model, "note": "Every call failed."}
    guess = np.array([done[str(p)] for p in got["post_id_hash"]])
    truth = got["views"].to_numpy(float)
    base = got["fmt_median_log_views"].to_numpy(float)
    y = got["target_log_lift"].to_numpy(float)
    lift = np.log1p(np.maximum(guess, 0)) - base
    return {
        "status": "COMPLETED", "model": model, "n_stratified_posts": len(sample), "n_completed": len(got),
        "log_mae": round(float(np.mean(np.abs(y - lift))), 4),
        "wape": round(float(np.sum(np.abs(truth - guess)) / truth.sum()), 4),
        "lift_direction_accuracy": round(float(np.mean(np.sign(lift) == np.sign(y))), 4),
        "ml_log_mae_same_posts": round(float(np.mean(np.abs(y - got["ml_lift"].to_numpy(float)))), 4),
    }
