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
    db_dir = Path(__file__).resolve().parents[1] / "infra" / "db"
    sql_files = (
        "init.sql",
        "02_ledger_migration.sql",
        "03_inbox_migration.sql",
        "04_accounts_migration.sql",
    )
    with psycopg.connect(os.environ["DB_ADMIN_DSN"], autocommit=True, prepare_threshold=None) as conn:
        for name in sql_files:
            conn.execute((db_dir / name).read_text(encoding="utf-8"))
        for role, password in passwords.items():
            conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
    print("[OK] schema + ledger/inbox/accounts migrations applied and role passwords rotated")


if __name__ == "__main__":
    main()
