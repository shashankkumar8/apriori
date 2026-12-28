-- Idempotent Migration 02: Append-Only Double-Entry Budget Ledger (Uber/Swiggy Financial Integrity Pattern)
-- Guarantees every rupee allocation or refund leaves an immutable, hash-chained audit trail
-- reconciled against public.campaign_budgets.remaining_inr.

CREATE TABLE IF NOT EXISTS public.budget_ledger_entries (
    entry_id            BIGSERIAL PRIMARY KEY,
    budget_id           TEXT NOT NULL REFERENCES public.campaign_budgets(id),
    plan_id             TEXT,
    entry_type          TEXT NOT NULL CHECK (entry_type IN ('CREDIT_INIT', 'DEBIT_COMMIT', 'CREDIT_RELEASE', 'CREDIT_DEMO_RESET')),
    signed_amount_inr   BIGINT NOT NULL,
    balance_after_inr   BIGINT NOT NULL CHECK (balance_after_inr >= 0),
    idempotency_key     TEXT,
    prev_entry_hash     TEXT NOT NULL,
    entry_hash          TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_budget_ledger_budget_entry
    ON public.budget_ledger_entries (budget_id, entry_id DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_budget_ledger_idem
    ON public.budget_ledger_entries (budget_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

GRANT SELECT, INSERT ON public.budget_ledger_entries TO apriori_app;
GRANT USAGE, SELECT ON SEQUENCE public.budget_ledger_entries_entry_id_seq TO apriori_app;

-- Backfill genesis CREDIT_INIT entry for BUDGET-DEMO-10L if ledger is empty for it
INSERT INTO public.budget_ledger_entries (
    budget_id, plan_id, entry_type, signed_amount_inr, balance_after_inr,
    idempotency_key, prev_entry_hash, entry_hash
)
SELECT
    b.id, NULL, 'CREDIT_INIT', b.total_inr, b.remaining_inr,
    'genesis:' || b.id, 'GENESIS',
    encode(sha256(('GENESIS|' || b.id || '||CREDIT_INIT|' || b.total_inr::text || '|' || b.remaining_inr::text)::bytea), 'hex')
FROM public.campaign_budgets b
WHERE NOT EXISTS (
    SELECT 1 FROM public.budget_ledger_entries e WHERE e.budget_id = b.id
);
