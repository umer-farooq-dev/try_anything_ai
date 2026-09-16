"""Bounded readiness probes. Worker round trips are reserved for the CLI smoke test."""
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.db import connection
from redis import Redis


def probe_database():
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()


def probe_cache():
    cache.get("tryanything:readiness")


def probe_broker():
    if not settings.HEALTH_CHECK_BROKER:
        return "disabled"
    client = Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        client.ping()
    finally:
        client.close()


def probe_storage():
    if settings.USE_S3:
        default_storage.connection.meta.client.head_bucket(Bucket=settings.S3_BUCKET_NAME)
    elif not Path(settings.MEDIA_ROOT).is_dir():
        raise OSError("Storage directory unavailable")


def readiness():
    result = {}
    for name, probe in (("database", probe_database), ("cache", probe_cache), ("broker", probe_broker), ("storage", probe_storage)):
        try:
            result[name] = probe() or "ok"
        except Exception:
            result[name] = "error"
    return result
