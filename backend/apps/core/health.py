"""Bounded readiness probes (ADR-020): DB, Redis cache, Celery broker, object storage."""

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from kombu import Connection

from . import storage


def probe_database():
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def probe_cache():
    cache.set("health:ready", "1", 5)
    if cache.get("health:ready") != "1":
        raise RuntimeError("cache round trip failed")


def probe_broker():
    with Connection(settings.CELERY_BROKER_URL, connect_timeout=2) as conn:
        conn.ensure_connection(max_retries=1)


def probe_storage():
    storage.client().head_bucket(Bucket=storage.bucket_name("public-assets"))


PROBES = {"database": probe_database, "cache": probe_cache, "broker": probe_broker, "storage": probe_storage}


def readiness() -> dict[str, str]:
    results = {}
    for name, probe in PROBES.items():
        try:
            probe()
            results[name] = "ok"
        except Exception:  # noqa: BLE001 - any failure means "not ready"; details stay out of the response
            results[name] = "unavailable"
    return results
