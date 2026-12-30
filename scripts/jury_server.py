"""Single-container, nonpersistent jury edition. Only HTTP is exposed."""
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

import psycopg
import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def start():
    directory = tempfile.mkdtemp(prefix="jury-")
    os.environ.update(
        DB_APP_DSN="postgresql://apriori_app@127.0.0.1:5432/postgres",
        DB_ADMIN_DSN="postgresql://postgres@127.0.0.1:5432/postgres",
        HMAC_RECEIPT_SECRET=secrets.token_hex(64),
        REDIS_URL="redis://127.0.0.1:6379/0",
    )
    subprocess.run(["initdb", "-D", directory, "-A", "trust", "-E", "UTF8"], check=True)
    subprocess.run(["pg_ctl", "-D", directory, "-o",
                    "-h 127.0.0.1 -k /tmp -c shared_buffers=16MB -c max_connections=24",
                    "-w", "start"], check=True)
    subprocess.run(["redis-server", "--bind", "127.0.0.1", "--dir", directory,
                    "--save", "", "--daemonize", "yes"], check=True)
    data = json.loads(Path("reports/serving.json").read_text())
    with psycopg.connect(os.environ["DB_ADMIN_DSN"], autocommit=True) as conn:
        for name in ["init.sql", "02_ledger_migration.sql", "03_inbox_migration.sql", "04_accounts_migration.sql"]:
            conn.execute((Path("schema") / name).read_text())
        conn.execute("""INSERT INTO corpus_metadata
            (corpus_version, corpus_source, dataset_sha256, creator_count, post_count, fetched_at)
            VALUES (%(corpus_version)s,%(corpus_source)s,%(dataset_sha256)s,%(creator_count)s,%(post_count)s,%(fetched_at)s)""",
                     data["meta"])
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO audit_leaky.leaky_audit_only VALUES
                (%(creator_alias_id)s,%(vertical)s,%(fetched_at)s,%(current_subscribers)s,0,
                %(simulated_rate_linear_inr)s,%(simulated_rate_sublinear_inr)s,%(simulated_rate_cpm_inr)s,false)""",
                [dict(row, fetched_at=data["meta"]["fetched_at"]) for row in data["rates"]])
    from backend.app.main import app

    app.mount("/assets", StaticFiles(directory="web/assets"))

    @app.get("/lab_results.json")
    def results():
        return FileResponse("web/lab_results.json")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse("web/favicon.svg")

    def index():
        return FileResponse("web/index.html", headers={"Cache-Control": "no-cache, must-revalidate"})

    for route in ["/", "/plan", "/lab", "/account", "/trust", "/privacy", "/terms"]:
        app.add_api_route(route, index, methods=["GET"], include_in_schema=False)
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    start()
