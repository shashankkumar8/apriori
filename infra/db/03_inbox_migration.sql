-- Idempotent Migration 03: Transactional Inbox (SAP Clean-Core / Exactly-Once Consumer Deduplication)
-- Pairs with public.outbox_events so Redis Streams XAUTOCLAIM redeliveries after a worker crash
-- never execute duplicate downstream webhook or WhatsApp dispatches.

CREATE TABLE IF NOT EXISTS public.inbox_processed_events (
    event_id        TEXT NOT NULL,
    consumer_group  TEXT NOT NULL,
    channel         TEXT NOT NULL,
    outcome_status  TEXT NOT NULL CHECK (outcome_status IN ('DISPATCHED', 'DLQ')),
    processed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (event_id, consumer_group, channel)
);

CREATE INDEX IF NOT EXISTS idx_inbox_processed_at
    ON public.inbox_processed_events (processed_at DESC);

GRANT SELECT, INSERT ON public.inbox_processed_events TO apriori_app;
