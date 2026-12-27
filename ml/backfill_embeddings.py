"""
Apriori Day-1/2 pgvector Embedding Backfill CLI.

Populates `public.posts_ledger.embedding` (vector(384)) using local
`sentence-transformers/all-MiniLM-L6-v2` so the HNSW cosine index
(`idx_posts_embedding_hnsw`) serves real semantic retrieval queries.

Connects via `DB_ADMIN_DSN` (only updates `embedding` where NULL; idempotent).
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

BATCH_SIZE = 256


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def backfill_embeddings(limit: int | None = None, batch_size: int = BATCH_SIZE) -> int:
    """Encode NULL embeddings in public.posts_ledger and write vector(384) back to Postgres."""
    from sentence_transformers import SentenceTransformer

    dsn = os.getenv(
        "DB_ADMIN_DSN",
        "postgresql://apriori_admin:apriori_admin_dev@localhost:6432/apriori",
    )

    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        sql = """
            SELECT post_id_hash, published_at, title_clean, tags_jsonb::text
            FROM public.posts_ledger
            WHERE embedding IS NULL
            ORDER BY published_at DESC
        """
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        cur.execute(sql + ";")
        rows = cur.fetchall()

    if not rows:
        print("[OK] All posts_ledger rows already have embeddings populated.")
        return 0

    print(f"[INFO] Encoding {len(rows)} posts with all-MiniLM-L6-v2 (batch_size={batch_size})...")
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    texts = [f"{title or ''} {tags or ''}".strip() for _, _, title, tags in rows]
    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=False,
        normalize_embeddings=True,
    )

    updates = [
        (_vec_literal(emb.tolist()), pid, pub_at)
        for (pid, pub_at, _, _), emb in zip(rows, embeddings, strict=True)
    ]

    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        for i in range(0, len(updates), 500):
            cur.executemany(
                """
                UPDATE public.posts_ledger
                SET embedding = %s::vector
                WHERE post_id_hash = %s AND published_at = %s;
                """,
                updates[i : i + 500],
            )
        conn.commit()

    print(f"[OK] Backfilled {len(updates)} vector(384) embeddings into public.posts_ledger.")
    return len(updates)


def main() -> None:
    backfill_embeddings()


if __name__ == "__main__":
    main()
