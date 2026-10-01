# syntax=docker/dockerfile:1.7
# ta-api image (docs/11 §2): serves website pages, /api/v1 and /control; the same image runs Celery workers and beat.
# Build context: repository root.

FROM node:22-slim AS assets
WORKDIR /repo/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --ignore-scripts
COPY ui/ ./
COPY backend/static /repo/backend/static
RUN npm run build

FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
COPY --from=assets /repo/backend/static ./static
# collectstatic needs importable production settings only; nothing connects to these dummy services.
RUN SECRET_KEY=build-only-not-a-secret-build-only-not-a-secret-000 \
    ALLOWED_HOSTS=build DATABASE_URL=postgres://build@localhost/build \
    STORAGE_ACCESS_KEY=build STORAGE_SECRET_KEY=build \
    python manage.py collectstatic --noinput --settings=config.settings.production \
 && useradd --create-home --uid 10001 app \
 && chown -R app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2)"
CMD ["gunicorn", "config.wsgi", "-w", "4", "-k", "gthread", "--threads", "4", "-b", "0.0.0.0:8000", "--timeout", "60"]

# ta-worker-ingestion (docs/11 §2): the same app plus Chromium for the JS-rendered pages a source lists (ADR-011).
# The api image is built with `--target runtime` (compose, CI) so it stays browser-free.
# It also classifies product images with MediaPipe (P3-T09): GL/GLib runtime libs + the pinned pose model,
# hash-checked (same hash as apps/ingestion/media.py POSE_MODEL_SHA256).
FROM runtime AS ingestion
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright \
    POSE_MODEL_PATH=/opt/models/pose_landmarker_lite.task
ADD --checksum=sha256:59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a \
    https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task \
    /opt/models/pose_landmarker_lite.task
RUN playwright install --with-deps chromium \
 && apt-get update && apt-get install -y --no-install-recommends libgl1 libgles2 libegl1 libglib2.0-0 \
 && chown -R app /opt/ms-playwright \
 && chmod 0644 /opt/models/pose_landmarker_lite.task \
 && rm -rf /var/lib/apt/lists/*
USER app
