FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# libgomp1 required for LightGBM; curl for container healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-backend.txt ./
RUN pip install --upgrade pip && \
    pip install -r requirements.txt -r requirements-backend.txt "scipy>=1.14,<2"

RUN useradd --create-home --shell /bin/bash apriori
COPY --chown=apriori:apriori config ./config
COPY --chown=apriori:apriori ml ./ml
COPY --chown=apriori:apriori backend ./backend

USER apriori
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
