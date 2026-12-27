"""Create tables and rotate role passwords on managed Postgres (Render, RDS, Cloud SQL). Safe to re-run.

    DB_ADMIN_DSN=... APP_DB_PASSWORD=... ML_DB_PASSWORD=... python -m scripts.bootstrap_db
"""

import os
from pathlib import Path

import psycopg
from psycopg import sql


def main() -> None:
    passwords = {
        "apriori_app": os.environ["APP_DB_PASSWORD"],
        "apriori_ml_ro": os.environ["ML_DB_PASSWORD"],
    }
    schema = (Path(__file__).resolve().parents[1] / "infra" / "db" / "init.sql").read_text(encoding="utf-8")
    with psycopg.connect(os.environ["DB_ADMIN_DSN"], autocommit=True, prepare_threshold=None) as conn:
        conn.execute(schema)
        for role, password in passwords.items():
            conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
    print("[OK] schema applied and role passwords rotated")


if __name__ == "__main__":
    main()
