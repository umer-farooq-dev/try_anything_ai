FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy
ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY . /app
RUN uv sync --locked --no-dev --no-editable && \
    python manage.py collectstatic --noinput --settings=root.settings.build && \
    useradd --create-home --uid 10001 appuser && \
    mkdir -p /app/media && chown -R appuser:appuser /app

FROM base AS tooling
RUN uv sync --locked --extra dev --no-editable && chown -R appuser:appuser /app
USER appuser

FROM base AS runtime
USER appuser
EXPOSE 8000
CMD ["gunicorn", "root.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--timeout", "60"]
