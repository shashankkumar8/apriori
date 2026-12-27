# Prompt to continue the work (paste into your coding agent at the repo root)

You are finishing Apriori for EnCode 2027 "Spend It Right". Read README.md, docs/APPROACH.md,
docs/SYSTEM_DESIGN.md and docs/ROADMAP.md first.

Rules:
- Never invent a metric, URL or test result. Numbers come from `ml/artifacts/eval_report.json` on real data.
- Never report smoke-seed numbers. The language model never produces a figure.
- Keep creators anonymised. Never commit `.env`, the blocklist or channel IDs.
- One change at a time: write a failing test, fix it, run `ruff check backend ml tests scripts`,
  `pytest -q tests` and `npm run build`, then commit.

Tasks, in order; stop and report after each:
1. Run the real harvest and pipeline. Report all four checks, including where the model loses.
2. Fix the `days_since_prev_upload` train/test skew. Report coverage and log-MAE before and after.
3. Deploy. Commit the real JSON artifacts and model files the API needs (not the parquet). Set ADMIN_TOKEN and
   CORS_ORIGINS, run `python -m scripts.bootstrap_db`, load the corpus, confirm `/ready` is 200.
4. Run `python -m scripts.load_test <url>` and record real latency. If cold p95 is over 15 s, compute
   walk-away prices after the plan is returned.
