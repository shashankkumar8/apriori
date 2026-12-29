-- Idempotent Migration 04: Optional User Accounts, HttpOnly Sessions & Plan Ownership
-- Safe to apply onto an existing PostgreSQL volume without wiping public.posts_ledger.

CREATE TABLE IF NOT EXISTS public.users (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.sessions (
    token_sha256 TEXT PRIMARY KEY,
    user_id      BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    expires_at   TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_expires_at
    ON public.sessions (expires_at);

CREATE TABLE IF NOT EXISTS public.plan_owners (
    plan_id TEXT PRIMARY KEY REFERENCES public.plan_revisions(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_plan_owners_user
    ON public.plan_owners (user_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON public.users, public.sessions, public.plan_owners TO apriori_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO apriori_app;
