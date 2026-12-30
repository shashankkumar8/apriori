# Apriori | Engineering handoff

## Reproduce the jury service

Extract the ZIP, start Docker Desktop in Linux mode and run from the extracted project root:

    docker build -f Dockerfile.jury -t apriori-jury .
    docker run --rm -p 127.0.0.1:8090:8000 apriori-jury

Open http://localhost:8090. Check /health and /lab. Enter the college sunscreen example, cut to 6 lakh, inspect the new allocation, approve and check the receipt. Use fictional briefs. This is a shared demo. Approvals use simulated money. A restart resets PostgreSQL, Redis and the signing key.

## High-level design

React and FastAPI share a single origin. Vite builds the client once. FastAPI reads the trained quantile forecasts, auditor and trend signals. A fresh PostgreSQL instance receives the simulated rates and corpus lineage. Redis caches decisions. SciPy solves each new allocation under the manager's constraints. The browser receives a signed approval after the database transaction. The outbox worker runs inside the web process. The public server uses Gemini with fallback. Local Docker runs without a key by default. Without a language model key, deterministic parsing and narration cover supported commands.

## Data contract

The model outputs are frozen. reports/serving.json contains anonymized price inputs and aggregated outcomes for replay. Outcomes are only used in the reveal route. Historic averages cover the held-out period, with varying numbers of uploads per creator. Counts reflect collection time and cannot reconstruct a day-14 outcome. The anonymous feature matrix is included for training. Raw channel data is excluded. The standalone HTML has a different single-post optimizer.

## Release priorities

1. Before judging, check the public page from a signed-out phone. Keep the offline file available for network outages. Rehearse one launch and one counteroffer. Explain a forecast miss.
2. For prospective validation, record immutable observation time, release time and the release-time feature set. Capture fixed-horizon outcomes at day 14 with permission. Reject features observed after the decision. Compare all methods on identical eligible posts, grouped by creator and rolling window. Publish the failure counts, interval score and calibration by category.
3. Before real campaigns, isolate tenants, turn off demo resets and external dispatch, move PostgreSQL and Redis to private managed services, rotate signing keys with version IDs, and restore a backup into staging. Confirm per-tenant budget reconciliation and idempotent outbox processing after simulated worker failure.
4. Before adding replicas, measure successful plans, successful approvals, p95 latency, oldest undelivered event and database connection saturation. Separate workers when queue delay grows. Set an error budget from pilot measurements. Roll back when completion rates regress. Review duplicate handling against the AWS transactional outbox guide at https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html

## Continuation prompt

Work from the current Apriori commit. Rebuild Dockerfile.jury from a fresh checkout. Test guest and signed-in planning, revision, approval, retry, receipt and reveal. Preserve the frozen replay as a regression fixture. Implement observation-time storage and a forward-only evaluation path for newly authorized data. Keep retrospective results separately labelled. Record actual failures and paired metrics. Require a restore drill and cross-tenant access tests before allowing real budgets. Report changed files, measured results, outstanding limitations and a rollback procedure.
