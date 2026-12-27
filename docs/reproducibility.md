# Reproducibility & Local Infrastructure Digests

## Pulled Container Image Digests
Captured from the live Docker host (`Docker Server 29.10.2`):

| Service | Tag in `infra/docker-compose.yml` | Verified RepoDigest |
| --- | --- | --- |
| `postgres` | `pgvector/pgvector:pg16` | `pgvector/pgvector@sha256:e6d8e5e37ceb25639628e11ca011b90ff6f2b7beb9c2698b2575f3b0038a4c30` |
| `pgbouncer` | `edoburu/pgbouncer:latest` | `edoburu/pgbouncer@sha256:60da975e9d47dd4785df5f855ee803dd54a185cc9509a6c81497b18756cabc08` |
| `redis` | `redis:7-alpine` | `redis@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` |

## Security Note on Local Dev Credentials
`infra/userlist.txt` and `infra/docker-compose.yml` contain **local Docker Compose development credentials only** (`apriori_admin_dev`, `apriori_app_dev`, `apriori_ml_ro_dev`). Never reuse these credentials outside a local sandbox. Production deployments must inject secrets via a managed secrets store and rotate passwords before exposing any port beyond `localhost`.

## Active Python Lockfile
Resolved Python `3.13.7` dependencies are pinned in `requirements.lock`.
