"""Regression gates: each test fails on the code it replaced."""

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import ml.feature_store as fs
from backend.app.arbiter import compute_walk_away_price, solve_milp_core
from backend.app.brief import question_if_it_matters, split_negations, understand_brief
from backend.app.llm_gateway import parse_deterministic_command
from backend.app.money import parse_inr
from backend.app.ops import install, webhook_allowed
from backend.app.portfolio_sim import simulate_portfolio
from backend.app.schemas import PlanConstraints
from ml.drift import psi


def _posts() -> pd.DataFrame:
    dates = pd.date_range("2026-01-01", "2026-12-15", freq="5D", tz="UTC")
    rng = np.random.default_rng(0)
    return pd.DataFrame({
        "post_id_hash": range(len(dates)), "creator_alias_id": "CR-001", "vertical": "tech_gadgets",
        "published_at": dates, "format_type": "long", "duration_sec": 300,
        "title_clean": [f"phone review {i % 7}" for i in range(len(dates))], "tags_text": "tech",
        "views": rng.integers(1000, 9000, len(dates)), "likes": 100, "comments": 5,
        "is_sponsored_cue": False, "has_asci_disclosure": False, "has_restricted_cue": False,
        "corpus_version": "test",
    })


def test_feature_builder_ignores_future_views(monkeypatch):
    monkeypatch.setenv("APRIORI_USE_MINILM", "false")
    cfg, base = fs.load_time_config(), _posts()
    shocked = base.copy()
    shocked.loc[shocked.published_at >= pd.Timestamp("2026-10-01", tz="UTC"), "views"] *= 1_000_000
    a, b = fs.build_causal_post_features(base, cfg), fs.build_causal_post_features(shocked, cfg)
    cols = [c for c in a.columns if c.startswith(("fmt_", "ewma", "recent5", "title_top", "sponsor"))]
    rows = a["split"].isin(["test", "plan"])
    assert rows.any()
    np.testing.assert_allclose(a.loc[rows, cols], b.loc[rows, cols])


def _cand(cid: str, fee: int) -> dict:
    return {"creator_alias_id": cid, "vertical": "tech_gadgets", "format_type": "long",
            "simulated_rate_sublinear_inr": fee, "pred_views_q10": 8_000, "pred_views_q50": 10_000,
            "pred_views_q90": 14_000, "usual_median_views": 10_000}


def test_walk_away_can_fall_below_an_inflated_quote():
    pool = [_cand("CR-001", 90_000)] + [_cand(f"CR-{i:03d}", 20_000) for i in range(2, 12)]
    c = PlanConstraints(brief_text="test", budget_inr=300_000)
    assert compute_walk_away_price(pool, c, "CR-001", 90_000) < 90_000


def test_portfolio_band_is_tighter_than_summed_quantiles():
    allocs = [{"creator_alias_id": f"CR-{i}", "vertical": "a" if i % 2 else "b", "posts": 1,
               "pred_views_q10": 5_000, "pred_views_q50": 10_000, "pred_views_q90": 20_000,
               "package_views_q50": 10_000} for i in range(8)]
    band = simulate_portfolio(allocs)
    assert 8 * 5_000 < band["q10"] < band["q50"] < band["q90"] < 8 * 20_000


def test_negation_does_not_flip_risk_or_topics():
    base = PlanConstraints(brief_text="x y z")
    out = parse_deterministic_command("we don't want viral stuff", base)["constraints"]
    assert out.risk_posture == "balanced"
    assert "gaming" not in split_negations("sunscreen launch, no gaming, please")[0]


def test_brief_keeps_every_named_topic(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    brief = PlanConstraints(brief_text="Launching a sunscreen for college students, budget 10 lakh")
    updated, info = understand_brief(brief)
    assert set(updated.verticals) == {"skincare_beauty", "college_lifestyle"}
    assert info["question"] is None and updated.budget_inr == 1_000_000


@pytest.mark.parametrize(("text", "budget"), [
    ("budget 10L for sunscreen", 1_000_000), ("we have 1 crore for a phone", 10_000_000),
    ("50k for a snack brand", 50_000), ("₹6,00,000 gym protein", 600_000),
    ("Rs. 250000 skincare", 250_000), ("humara budget 5 lakh hai", 500_000),
    ("don't cut the budget, sunscreen 8 lakh", 800_000),
])
def test_indian_budget_formats(text, budget, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert understand_brief(PlanConstraints(brief_text=text))[0].budget_inr == budget


def test_hinglish_negation_and_creator_ids_are_safe():
    base = PlanConstraints(brief_text="x y z")
    assert parse_deterministic_command("viral nahi chahiye", base)["constraints"].risk_posture == "balanced"
    assert parse_inr("why not CR-019") is None


@pytest.mark.parametrize("budget", [0, 1_000, 500_000_000])
def test_extreme_budgets_never_overspend(budget):
    pool = [_cand(f"CR-{i:03d}", 20_000) for i in range(1, 9)]
    sol = solve_milp_core(pool, PlanConstraints(brief_text="test", budget_inr=budget))
    spent = sum(r["total_fee_inr"] for r in sol.get("selected", []))
    assert spent <= budget


def test_webhook_guard_blocks_internal_addresses(monkeypatch):
    monkeypatch.setenv("WEBHOOK_ALLOWLIST", "hooks.example.com")
    assert webhook_allowed("https://hooks.example.com/x") and webhook_allowed(None)
    for url in ("http://169.254.169.254/latest", "https://localhost/x", "http://hooks.example.com/x"):
        assert not webhook_allowed(url)


def test_admin_routes_are_closed_and_posts_are_rate_limited(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")

    class Down:
        def __getattr__(self, name):
            raise ConnectionError

    app = FastAPI()
    install(app, Down())
    app.post("/api/x")(lambda: {})
    client = TestClient(app)
    assert client.post("/api/cron/ttl-purge").status_code == 401
    assert client.get("/metrics").status_code == 401
    assert [client.post("/api/x").status_code for _ in range(3)] == [200, 200, 429]


def test_drift_index_flags_a_shift_only():
    rng = np.random.default_rng(1)
    base = rng.normal(size=4000)
    assert psi(base, rng.normal(size=4000)) < 0.1 < psi(base, rng.normal(1.0, 1.0, 4000))


@pytest.mark.parametrize(("text", "budget"), [
    ("sunscreen, budget 500 rupees", 500), ("sunscreen, budget 0", 0), ("कॉलेज के लिए सनस्क्रीन, बजट ५ लाख", 500_000),
])
def test_stated_budget_is_never_replaced_by_the_default(text, budget, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    updated, _ = understand_brief(PlanConstraints(brief_text=text, budget_inr=1_000_000))
    assert updated.budget_inr == budget


def test_unknown_product_asks_instead_of_guessing(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    updated, info = understand_brief(PlanConstraints(brief_text="we sell cement to builders, 10 lakh"))
    assert "could not match" in question_if_it_matters([], updated, info)["text"]
