# Verified PostgreSQL Query Plans (Bounded Causal Window, Real YouTube Corpus)

Executed via `DB_ML_RO_DSN` (PgBouncer port `6432`, `prepare_threshold=None`) on `yt_v1_20261227` (`youtube_api_v3`, 178 creators, 26557 posts).

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*) FROM public.posts_ledger
WHERE published_at >= '2026-01-01T00:00:00Z'::timestamptz
  AND published_at <= '2026-09-16T23:59:59Z'::timestamptz;
```

```text
Aggregate  (cost=817.05..817.06 rows=1 width=8) (actual time=22.447..22.450 rows=1 loops=1)
  Buffers: shared hit=947 read=27
  ->  Append  (cost=0.00..783.28 rows=13509 width=0) (actual time=0.010..21.455 rows=13501 loops=1)
        Buffers: shared hit=947 read=27
        ->  Seq Scan on posts_2026_q1 posts_ledger_1  (cost=0.00..152.82 rows=2788 width=0) (actual time=0.009..4.504 rows=2788 loops=1)
              Filter: ((published_at >= '2026-01-01 00:00:00+00'::timestamp with time zone) AND (published_at <= '2026-09-16 23:59:59+00'::timestamp with time zone))
              Buffers: shared hit=111
        ->  Index Only Scan using posts_2026_q2_published_at_idx on posts_2026_q2 posts_ledger_2  (cost=0.28..233.49 rows=5061 width=0) (actual time=0.037..10.060 rows=5061 loops=1)
              Index Cond: ((published_at >= '2026-01-01 00:00:00+00'::timestamp with time zone) AND (published_at <= '2026-09-16 23:59:59+00'::timestamp with time zone))
              Heap Fetches: 304
              Buffers: shared hit=280 read=12
        ->  Index Only Scan using posts_2026_q3_published_at_idx on posts_2026_q3 posts_ledger_3  (cost=0.28..329.43 rows=5660 width=0) (actual time=0.198..5.238 rows=5652 loops=1)
              Index Cond: ((published_at >= '2026-01-01 00:00:00+00'::timestamp with time zone) AND (published_at <= '2026-09-16 23:59:59+00'::timestamp with time zone))
              Heap Fetches: 578
              Buffers: shared hit=556 read=15
Planning:
  Buffers: shared hit=689 read=8
Planning Time: 15.366 ms
Execution Time: 22.803 ms
```

Partition pruning check (all absent = pruned): `{'posts_2025_h2': True, 'posts_2026_q4': True, 'posts_default': True}`
