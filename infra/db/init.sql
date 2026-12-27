-- Apriori PostgreSQL 16 + pgvector Schema (Day 1 Foundation)
-- Enforces DB-level anti-leakage quarantine, temporal range partitioning, and ACID governance.

CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Least-Privilege Roles (accessed via dedicated PgBouncer DSNs)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'apriori_app') THEN
        CREATE ROLE apriori_app LOGIN PASSWORD 'apriori_app_dev';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'apriori_ml_ro') THEN
        CREATE ROLE apriori_ml_ro LOGIN PASSWORD 'apriori_ml_ro_dev';
    END IF;
END
$$;

-- 2. Physically Quarantined Schema for Retrospective / Static Scrape Fields
CREATE SCHEMA IF NOT EXISTS audit_leaky;
REVOKE ALL ON SCHEMA audit_leaky FROM PUBLIC;
REVOKE ALL ON SCHEMA audit_leaky FROM apriori_ml_ro;

CREATE TABLE IF NOT EXISTS audit_leaky.leaky_audit_only (
    creator_alias_id             TEXT PRIMARY KEY,
    vertical                     TEXT NOT NULL,
    snapshot_scraped_at          TIMESTAMPTZ NOT NULL,
    current_subscribers          BIGINT NOT NULL CHECK (current_subscribers >= 0),
    total_channel_views          BIGINT NOT NULL CHECK (total_channel_views >= 0),
    simulated_rate_linear_inr    INTEGER NOT NULL CHECK (simulated_rate_linear_inr > 0),
    simulated_rate_sublinear_inr INTEGER NOT NULL CHECK (simulated_rate_sublinear_inr > 0),
    simulated_rate_cpm_inr       INTEGER NOT NULL CHECK (simulated_rate_cpm_inr > 0),
    is_synthetic_smoke           BOOLEAN NOT NULL DEFAULT FALSE
);

-- 3. Immutable Corpus Metadata & Lineage
CREATE TABLE IF NOT EXISTS public.corpus_metadata (
    corpus_version      TEXT PRIMARY KEY,
    corpus_source       TEXT NOT NULL CHECK (corpus_source IN ('youtube_api_v3', 'smoke_seed')),
    dataset_sha256      TEXT NOT NULL,
    creator_count       INTEGER NOT NULL,
    post_count          INTEGER NOT NULL,
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    notes               TEXT
);

-- 4. Declarative RANGE-Partitioned Causal Posts Ledger (Partition Key: published_at)
-- PostgreSQL prunes future partitions automatically on pre-cutoff queries.
CREATE TABLE IF NOT EXISTS public.posts_ledger (
    post_id_hash        TEXT NOT NULL,
    creator_alias_id    TEXT NOT NULL,
    vertical            TEXT NOT NULL,
    published_at        TIMESTAMPTZ NOT NULL,
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    format_type         TEXT NOT NULL CHECK (format_type IN ('short', 'long')),
    duration_sec        INTEGER NOT NULL CHECK (duration_sec >= 0),
    title_clean         TEXT NOT NULL,
    tags_jsonb          JSONB NOT NULL DEFAULT '[]'::jsonb,
    views               BIGINT NOT NULL CHECK (views >= 0),
    likes               BIGINT NOT NULL CHECK (likes >= 0),
    comments            BIGINT NOT NULL CHECK (comments >= 0),
    comments_disabled   BOOLEAN NOT NULL DEFAULT FALSE,
    is_sponsored_cue    BOOLEAN NOT NULL DEFAULT FALSE,
    has_asci_disclosure BOOLEAN NOT NULL DEFAULT FALSE,
    has_restricted_cue  BOOLEAN NOT NULL DEFAULT FALSE,
    embedding           vector(384),
    corpus_version      TEXT NOT NULL,
    PRIMARY KEY (post_id_hash, published_at)
) PARTITION BY RANGE (published_at);

CREATE TABLE IF NOT EXISTS public.posts_2025_h2 PARTITION OF public.posts_ledger
    FOR VALUES FROM ('2025-07-01T00:00:00Z') TO ('2026-01-01T00:00:00Z');
CREATE TABLE IF NOT EXISTS public.posts_2026_q1 PARTITION OF public.posts_ledger
    FOR VALUES FROM ('2026-01-01T00:00:00Z') TO ('2026-04-01T00:00:00Z');
CREATE TABLE IF NOT EXISTS public.posts_2026_q2 PARTITION OF public.posts_ledger
    FOR VALUES FROM ('2026-04-01T00:00:00Z') TO ('2026-07-01T00:00:00Z');
CREATE TABLE IF NOT EXISTS public.posts_2026_q3 PARTITION OF public.posts_ledger
    FOR VALUES FROM ('2026-07-01T00:00:00Z') TO ('2026-10-01T00:00:00Z');
CREATE TABLE IF NOT EXISTS public.posts_2026_q4 PARTITION OF public.posts_ledger
    FOR VALUES FROM ('2026-10-01T00:00:00Z') TO ('2027-01-01T00:00:00Z');
CREATE TABLE IF NOT EXISTS public.posts_default PARTITION OF public.posts_ledger DEFAULT;

CREATE INDEX IF NOT EXISTS idx_posts_creator_fmt_pub
    ON public.posts_ledger (creator_alias_id, format_type, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_posts_vertical_pub
    ON public.posts_ledger (vertical, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_posts_published_at
    ON public.posts_ledger (published_at DESC);
CREATE INDEX IF NOT EXISTS idx_posts_fetched_ttl
    ON public.posts_ledger (fetched_at);
CREATE INDEX IF NOT EXISTS idx_posts_tags_gin
    ON public.posts_ledger USING GIN (tags_jsonb);
CREATE INDEX IF NOT EXISTS idx_posts_embedding_hnsw
    ON public.posts_ledger USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 5. CP / ACID Operational & Governance Tables (Decoupled from posts_ledger so 30-day TTL purges preserve history)
CREATE TABLE IF NOT EXISTS public.campaign_budgets (
    id                  TEXT PRIMARY KEY,
    brand_name          TEXT NOT NULL,
    total_inr           BIGINT NOT NULL CHECK (total_inr > 0),
    remaining_inr       BIGINT NOT NULL CHECK (remaining_inr >= 0),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.plan_revisions (
    id                      TEXT PRIMARY KEY,
    parent_revision_id      TEXT,
    budget_id               TEXT NOT NULL REFERENCES public.campaign_budgets(id),
    version                 INTEGER NOT NULL DEFAULT 1,
    status                  TEXT NOT NULL CHECK (status IN ('DRAFT', 'APPROVED_PENDING_DISPATCH', 'APPROVED_DISPATCHED', 'APPROVAL_FAILED')),
    allocated_inr           BIGINT NOT NULL CHECK (allocated_inr >= 0),
    constraints_json        JSONB NOT NULL,
    plan_artifact_json      JSONB NOT NULL,
    diff_json               JSONB,
    dataset_sha256          TEXT NOT NULL,
    feature_schema_ver      TEXT NOT NULL,
    model_artifact_sha256   TEXT NOT NULL,
    plan_hash               TEXT NOT NULL,
    receipt_hmac            TEXT,
    prompt_hash             TEXT,
    model_id                TEXT,
    firewall_verdict        TEXT NOT NULL CHECK (firewall_verdict IN ('PASS', 'REJECTED_FALLBACK', 'BYPASSED')),
    fallback_reason         TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    approved_at             TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_plan_revisions_budget_created
    ON public.plan_revisions (budget_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.idempotency_keys (
    idempotency_key     TEXT PRIMARY KEY,
    request_hash        TEXT NOT NULL,
    status_code         INTEGER NOT NULL,
    response_json       JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at          TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.outbox_events (
    event_id            TEXT PRIMARY KEY,
    aggregate_id        TEXT NOT NULL,
    event_type          TEXT NOT NULL,
    payload_json        JSONB NOT NULL,
    published_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_outbox_unpublished
    ON public.outbox_events (created_at) WHERE published_at IS NULL;

CREATE TABLE IF NOT EXISTS public.delivery_attempts (
    id                  BIGSERIAL PRIMARY KEY,
    event_id            TEXT NOT NULL REFERENCES public.outbox_events(event_id),
    channel             TEXT NOT NULL CHECK (channel IN ('webhook', 'whatsapp_graph')),
    attempt_no          INTEGER NOT NULL CHECK (attempt_no >= 1),
    status              TEXT NOT NULL CHECK (status IN ('SUCCEEDED', 'FAILED')),
    http_status         INTEGER,
    error_summary       TEXT,
    attempted_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (event_id, channel, attempt_no)
);

CREATE TABLE IF NOT EXISTS public.dead_letter_events (
    dlq_id              BIGSERIAL PRIMARY KEY,
    event_id            TEXT NOT NULL,
    channel             TEXT NOT NULL,
    sanitized_payload   JSONB NOT NULL,
    failure_reason      TEXT NOT NULL,
    replayed_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.brand_memory (
    memory_id           TEXT PRIMARY KEY,
    brand_name          TEXT NOT NULL,
    rule_type           TEXT NOT NULL CHECK (rule_type IN ('rate_override', 'risk_posture', 'policy_cap', 'post_mortem_lesson')),
    rule_key            TEXT NOT NULL,
    rule_value_json     JSONB NOT NULL,
    active              BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (brand_name, rule_type, rule_key)
);

INSERT INTO public.campaign_budgets (id, brand_name, total_inr, remaining_inr)
VALUES ('BUDGET-DEMO-10L', 'Apriori Demo Brand', 1000000, 1000000)
ON CONFLICT (id) DO NOTHING;

-- 6. Strict Role Grants (apriori_ml_ro is mathematically blocked from audit_leaky)
GRANT USAGE ON SCHEMA public TO apriori_app, apriori_ml_ro;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO apriori_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO apriori_app;

GRANT USAGE ON SCHEMA audit_leaky TO apriori_app;
GRANT SELECT ON ALL TABLES IN SCHEMA audit_leaky TO apriori_app;

GRANT SELECT ON public.posts_ledger, public.corpus_metadata TO apriori_ml_ro;
REVOKE ALL ON SCHEMA audit_leaky FROM apriori_ml_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA audit_leaky FROM apriori_ml_ro;
