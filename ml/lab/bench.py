"""Real-data benchmark on the public 'Trending YouTube Video Statistics' India file (Nov 2017 - Jun 2018).

    python -m ml.lab.bench path/to/INvideos.csv

Limit that matters: every row is a video that TRENDED, so this is not a random sample of a creator's posts.
Views are those at the first trending appearance. Creator prices in the portfolio test are simulated.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, hstack, identity, vstack
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge

OUT = Path(__file__).resolve().parents[2] / "frontend" / "public" / "lab_results.json"
HISTORY = ["n_prior", "med5", "mean5", "med_all", "std_all", "gap_days", "last"]
CONTEXT = ["category_id", "cat_prior", "hour", "dow"]
TEXT = ["title_len", "caps", "digits", "punct", "n_tags", "desc_len"] + [f"svd{i}" for i in range(12)]
QUANTILES = (0.1, 0.5, 0.9)


def load(path: str) -> pd.DataFrame:
    d = pd.read_csv(path, encoding_errors="replace", on_bad_lines="skip", engine="python")
    d["pub"] = pd.to_datetime(d["publish_time"], utc=True, errors="coerce").dt.tz_localize(None)
    d["seen"] = pd.to_datetime(d["trending_date"], format="%y.%d.%m", errors="coerce")
    d["views"] = pd.to_numeric(d["views"], errors="coerce")
    d = d.dropna(subset=["pub", "seen", "views", "channel_title", "title"])
    d = d.sort_values("seen").drop_duplicates("video_id", keep="first")
    d = d[d["pub"] >= "2017-11-01"].sort_values("pub").reset_index(drop=True)
    # Creators are anonymised before anything is stored.
    d["creator"] = [f"IN-{hashlib.sha256(c.encode()).hexdigest()[:6]}" for c in d["channel_title"]]
    d["y"] = np.log1p(d["views"])
    return d


def features(d: pd.DataFrame, train_end: pd.Timestamp) -> pd.DataFrame:
    d = d.copy()
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4), max_features=4000, min_df=5)
    vec.fit(d.loc[d["pub"] < train_end, "title"])
    svd = TruncatedSVD(12, random_state=0).fit(vec.transform(d.loc[d["pub"] < train_end, "title"]))
    d[[f"svd{i}" for i in range(12)]] = svd.transform(vec.transform(d["title"]))
    t = d["title"].astype(str)
    d["title_len"], d["digits"] = t.str.len(), t.str.count(r"\d")
    d["caps"] = [sum(c.isupper() for c in s) / max(len(s), 1) for s in t]
    d["punct"] = t.str.count(r"[!?|]")
    d["n_tags"] = d["tags"].astype(str).str.count(r"\|") + 1
    d["desc_len"] = d["description"].fillna("").astype(str).str.len()
    d["hour"], d["dow"] = d["pub"].dt.hour, d["pub"].dt.dayofweek
    cat_prior = d[d["seen"] < train_end].groupby("category_id")["y"].median()
    d["cat_prior"] = d["category_id"].map(cat_prior).fillna(d.loc[d["seen"] < train_end, "y"].median())

    cols = {c: np.full(len(d), np.nan) for c in HISTORY}
    for _, g in d.groupby("creator", sort=False):
        pub, seen, y = g["pub"].to_numpy(), g["seen"].to_numpy(), g["y"].to_numpy()
        for pos, i in enumerate(g.index):
            known = seen < pub[pos].astype("datetime64[D]")  # results visible before this upload day
            cols["n_prior"][i] = known.sum()
            if known.any():
                h = y[known]
                cols["med5"][i], cols["mean5"][i] = np.median(h[-5:]), np.log1p(np.expm1(h[-5:]).mean())
                cols["med_all"][i], cols["std_all"][i] = np.median(h), h.std()
                cols["last"][i] = h[-1]
                cols["gap_days"][i] = (pub[pos] - pub[known][-1]) / np.timedelta64(1, "D")
    for c, v in cols.items():
        d[c] = v
    return d[d["n_prior"] >= 3].reset_index(drop=True)


def fit(train: pd.DataFrame, cols: list[str]) -> dict:
    target = train["y"] - train["med5"]
    return {q: lgb.train({"objective": "quantile", "alpha": q, "learning_rate": 0.02, "num_leaves": 15,
                          "min_data_in_leaf": 40, "lambda_l2": 2.0, "feature_fraction": 0.8, "verbose": -1,
                          "seed": 1, "deterministic": True, "num_threads": 1},
                         lgb.Dataset(train[cols], target), 500) for q in QUANTILES}


def predict(models: dict, frame: pd.DataFrame, cols: list[str]) -> np.ndarray:
    base = frame["med5"].to_numpy()
    out = np.stack([models[q].predict(frame[cols]) + base for q in QUANTILES], axis=1)
    return np.sort(out, axis=1)  # monotone rearrangement


def cqr_offset(scores: np.ndarray, alpha: float) -> float:
    n = len(scores)
    return float(np.quantile(scores, min(1.0, np.ceil((n + 1) * (1 - alpha)) / n), method="higher"))


def adaptive_conformal(cal_scores, test, q, gamma=0.02, target=0.2):
    """Gibbs & Candes (2021): move alpha after each day using only results already visible."""
    lo, hi = np.zeros(len(test)), np.zeros(len(test))
    alpha, pool = target, list(cal_scores)
    y, days = test["y"].to_numpy(), test["pub"].dt.normalize().to_numpy()
    seen = test["seen"].to_numpy()
    pending: list[int] = []
    for day in np.unique(days):
        ready = [i for i in pending if seen[i] < day]
        for i in ready:
            score = max(q[i, 0] - y[i], y[i] - q[i, 2])
            alpha = float(np.clip(alpha + gamma * (target - float(not lo[i] <= y[i] <= hi[i])), 0.02, 0.6))
            pool.append(score)
        pending = [i for i in pending if i not in set(ready)]
        off = cqr_offset(np.asarray(pool[-800:]), alpha)
        for i in np.flatnonzero(days == day):
            lo[i], hi[i] = q[i, 0] - off, q[i, 2] + off
            pending.append(int(i))
    return lo, hi


def mae(y, p):
    return float(np.mean(np.abs(y - p)))


def cluster_ci(gain: np.ndarray, groups: np.ndarray, n=2000):
    g = pd.DataFrame({"g": groups, "v": gain}).groupby("g")["v"].agg(["sum", "count"]).to_numpy()
    rng = np.random.default_rng(3)
    stats = [s[:, 0].sum() / s[:, 1].sum() for s in (g[rng.integers(0, len(g), len(g))] for _ in range(n))]
    return [round(float(v), 4) for v in np.quantile(stats, [0.025, 0.975])]


# ---------- portfolio: scenario optimisation with a downside (CVaR) term ----------

def scenarios(q: np.ndarray, s=200, rho=0.2, seed=5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    z = np.sqrt(rho) * rng.standard_normal((s, 1)) + np.sqrt(1 - rho) * rng.standard_normal((s, len(q)))
    sigma = np.where(z < 0, (q[:, 1] - q[:, 0]) / 1.2816, (q[:, 2] - q[:, 1]) / 1.2816)
    return np.expm1(q[:, 1] + sigma * z)


def solve_cvar(v: np.ndarray, cost: np.ndarray, budget: float, lam: float, alpha=0.2, cap=0.3) -> np.ndarray:
    """max (1-lam) E[views] + lam CVaR_alpha[views]  (Rockafellar-Uryasev linearisation)."""
    s, n = v.shape
    scale = v.mean()
    v = v / scale
    c = -np.concatenate([(1 - lam) * v.mean(axis=0), [lam], -lam / (alpha * s) * np.ones(s)])
    shortfall = hstack([csr_matrix(-v), csr_matrix(np.ones((s, 1))), -identity(s, format="csr")])
    spend = hstack([csr_matrix(cost / budget), csr_matrix((1, 1 + s))])
    A = vstack([shortfall, spend]).tocsr()
    ub = np.concatenate([np.zeros(s), [1.0]])
    lower = np.concatenate([np.zeros(n), [-np.inf], np.zeros(s)])
    upper = np.concatenate([(cost <= cap * budget).astype(float), [np.inf], np.full(s, np.inf)])
    res = milp(c, constraints=LinearConstraint(A, -np.inf, ub), bounds=Bounds(lower, upper),
               integrality=np.concatenate([np.ones(n), np.zeros(1 + s)]),
               options={"time_limit": 5, "mip_rel_gap": 0.01})
    return np.flatnonzero(res.x[:n] > 0.5) if res.x is not None else np.array([], int)


def portfolio_backtest(test: pd.DataFrame, q: np.ndarray) -> dict:
    """Each fortnight: pick creators using their first upload's forecast, score on that real upload."""
    rows = {k: [] for k in ("cvar", "mean_only", "recent_average", "biggest_creators")}
    costs, budget = [], 1_000_000
    frame = test.assign(q0=q[:, 0], q1=q[:, 1], q2=q[:, 2])
    for _, w in frame.groupby(pd.Grouper(key="pub", freq="14D")):
        pool = w.drop_duplicates("creator")
        if len(pool) < 25:
            continue
        price = 40 * np.expm1(pool["med_all"].to_numpy()) ** 0.75  # simulated fee
        price = np.round(price, -2)
        truth = pool["views"].to_numpy()
        qq = pool[["q0", "q1", "q2"]].to_numpy()
        sim = scenarios(qq)

        def greedy(order, price=price):
            left, out = budget, []
            for i in order:
                if price[i] <= left and price[i] <= 0.3 * budget:
                    out.append(i)
                    left -= price[i]
            return np.array(out, int)

        picks = {
            "cvar": solve_cvar(sim, price, budget, 0.5),
            "mean_only": solve_cvar(sim, price, budget, 0.0),
            "recent_average": solve_cvar(np.expm1(pool["mean5"].to_numpy())[None, :], price, budget, 0.0),
            "biggest_creators": greedy(np.argsort(-pool["med_all"].to_numpy())),
        }
        for name, p in picks.items():
            rows[name].append(float(truth[p].sum()))
            if name == "cvar":
                costs.append(float(price[p].sum()))
    return {
        "windows": len(rows["cvar"]), "budget_inr_simulated": budget,
        "total_real_views": {k: int(sum(v)) for k, v in rows.items()},
        "worst_window_views": {k: int(min(v)) for k, v in rows.items() if v},
        "per_window": {k: [int(x) for x in v] for k, v in rows.items()},
    }


# ---------- pilot, then update: Bayesian correction per creator ----------

def pilot_update(cal_resid: pd.DataFrame, test: pd.DataFrame, q: np.ndarray) -> dict:
    """Shift a creator's forecast by their own observed pilot errors, shrunk towards zero."""
    between = cal_resid.groupby("c")["r"].mean().var()
    within = cal_resid.groupby("c")["r"].var().mean()
    k_shrink = float(within / max(between, 1e-6))
    resid = test["y"].to_numpy() - q[:, 1]
    out = []
    groups = [g.index.to_numpy() for _, g in test.groupby("creator") if len(g) >= 6]
    for k in range(0, 5):
        errs, base = [], []
        for idx in groups:
            r = resid[idx]
            shift = r[:k].sum() / (k + k_shrink) if k else 0.0
            errs.extend(np.abs(r[5:] - shift))  # same evaluation posts for every k
            base.extend(np.abs(r[5:]))
        out.append({"pilots": k, "log_mae": round(float(np.mean(errs)), 4)})
    return {"creators": len(groups), "shrinkage_k": round(k_shrink, 2), "curve": out}


def main(path: str) -> None:
    raw = load(path)
    train_end, cal_end = pd.Timestamp("2018-03-01"), pd.Timestamp("2018-04-10")
    d = features(raw, train_end)
    train = d[d["seen"] < train_end]
    cal = d[(d["pub"] >= train_end) & (d["seen"] < cal_end)].reset_index(drop=True)
    test = d[d["pub"] >= cal_end].reset_index(drop=True)
    y = test["y"].to_numpy()

    ablation, preds = [], {}
    for name, cols in {"history only": HISTORY, "+ context": HISTORY + CONTEXT,
                       "+ title and text": HISTORY + CONTEXT + TEXT}.items():
        m = fit(train, cols)
        preds[name] = (m, predict(m, test, cols), cols)
    best_name = min(preds, key=lambda k: mae(cal["y"], predict(preds[k][0], cal, preds[k][2])[:, 1]))
    models, q, cols = preds[best_name]  # chosen on calibration data, never on test
    ridge = Ridge(alpha=10).fit(train[HISTORY + CONTEXT].fillna(0), train["y"] - train["med5"])
    point = {
        "Creator's recent average": test["mean5"].to_numpy(),
        "Creator's recent median": test["med5"].to_numpy(),
        "Ridge regression": ridge.predict(test[HISTORY + CONTEXT].fillna(0)) + test["med5"].to_numpy(),
    }
    for name, (_, p, _) in preds.items():
        point[f"LightGBM, {name}"] = p[:, 1]
    ablation = [{"model": k, "log_mae": round(mae(y, v), 4),
                 "within_2x": round(float(np.mean(np.abs(y - v) <= np.log(2))), 4)} for k, v in point.items()]
    chosen = q[:, 1]
    strongest = min(list(point)[:2], key=lambda k: mae(y, point[k]))

    qc = predict(models, cal, cols)
    scores = np.maximum(qc[:, 0] - cal["y"], cal["y"] - qc[:, 2]).to_numpy()
    off = cqr_offset(scores, 0.2)
    bands = {"Raw quantile model": (q[:, 0], q[:, 2]), "Split conformal": (q[:, 0] - off, q[:, 2] + off),
             "Adaptive conformal": adaptive_conformal(scores, test, q)}
    week = test["pub"].dt.to_period("W").dt.start_time.dt.strftime("%d %b")
    order = test.groupby(week)["pub"].min().sort_values().index.tolist()
    calibration = {}
    for name, (lo, hi) in bands.items():
        hit = (y >= lo) & (y <= hi)
        by = pd.Series(hit).groupby(week.to_numpy()).mean()
        calibration[name] = {"coverage": round(float(hit.mean()), 4), "median_width_ratio": round(float(np.exp(np.median(hi - lo))), 2),
                             "weekly": [{"week": w, "coverage": round(float(by[w]), 3)} for w in order]}

    folds = []
    for start in ("2018-02-01", "2018-03-15", "2018-05-01"):
        s, e = pd.Timestamp(start), pd.Timestamp(start) + pd.Timedelta(days=45)
        dd = features(raw, s)
        tr, te = dd[dd["seen"] < s], dd[(dd["pub"] >= s) & (dd["pub"] < e)]
        m = fit(tr, cols)
        folds.append({"test_from": start, "n": len(te), "model": round(mae(te["y"], predict(m, te, cols)[:, 1]), 4),
                      "recent_median": round(mae(te["y"], te["med5"]), 4), "recent_average": round(mae(te["y"], te["mean5"]), 4)})

    gain_imp = models[0.5].feature_importance("gain")
    names = pd.Series(gain_imp, index=cols)
    names.index = ["title text" if c.startswith("svd") else c for c in names.index]
    imp = (names.groupby(level=0).sum() / names.sum()).sort_values(ascending=False).head(8)

    cal_resid = pd.DataFrame({"c": cal["creator"], "r": cal["y"] - qc[:, 1]})
    lo, hi = bands["Adaptive conformal"]
    examples = []
    for creator, g in test.groupby("creator"):
        if len(g) >= 10 and len(examples) < 6:
            idx = g.index[:12]
            examples.append({"creator": creator, "posts": [
                {"date": test.at[i, "pub"].strftime("%d %b"), "low": int(np.expm1(q[i, 0])), "mid": int(np.expm1(q[i, 1])),
                 "high": int(np.expm1(q[i, 2])), "actual": int(test.at[i, "views"])} for i in idx]})

    result = {
        "data": {"source": "Trending YouTube Video Statistics, India (public dataset)", "videos": len(raw),
                 "eligible": len(d), "creators": int(d["creator"].nunique()), "train": len(train), "cal": len(cal),
                 "test": len(test), "train_until": "2018-03-01", "test_from": "2018-04-10",
                 "caveat": "Only videos that trended. Fees are simulated."},
        "chosen_model": f"LightGBM, {best_name}", "ablation": ablation,
        "gain_vs_best_simple": {"baseline": strongest, "pct": round((mae(y, point[strongest]) - mae(y, chosen)) / mae(y, point[strongest]) * 100, 2),
                                "ci95": cluster_ci(np.abs(y - point[strongest]) - np.abs(y - chosen), test["creator"].to_numpy())},
        "calibration": calibration, "rolling_origin": folds,
        "importance": [{"feature": k, "share": round(float(v), 4)} for k, v in imp.items()],
        "portfolio": portfolio_backtest(test, np.stack([lo, q[:, 1], hi], axis=1)),
        "pilot": pilot_update(cal_resid, test, q), "examples": examples,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("examples", "calibration", "portfolio")}, indent=None))
    print({k: (v["coverage"], v["median_width_ratio"]) for k, v in calibration.items()})
    print(result["portfolio"]["windows"], result["portfolio"]["total_real_views"], result["portfolio"]["worst_window_views"])


if __name__ == "__main__":
    main(sys.argv[1])
