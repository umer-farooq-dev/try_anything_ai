import json
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from src.core.health import readiness
from src.core.tasks import health_roundtrip


class Command(BaseCommand):
    help = "Check database/cache/broker/storage; optional real worker and storage round trips."

    def add_arguments(self, parser):
        parser.add_argument("--roundtrip", action="store_true")

    def handle(self, *args, **options):
        checks = readiness()
        if options["roundtrip"]:
            nonce = uuid.uuid4().hex
            key = f"health/{nonce}.txt"
            saved = None
            try:
                cache.set(key, nonce, timeout=30)
                checks["cache_roundtrip"] = "ok" if cache.get(key) == nonce else "error"
            except Exception:
                checks["cache_roundtrip"] = "error"
            finally:
                try:
                    cache.delete(key)
                except Exception:
                    checks["cache_roundtrip"] = "error"
            try:
                saved = default_storage.save(key, ContentFile(nonce.encode()))
                with default_storage.open(saved, "rb") as handle:
                    checks["storage_roundtrip"] = "ok" if handle.read() == nonce.encode() else "error"
            except Exception:
                checks["storage_roundtrip"] = "error"
            finally:
                if saved:
                    try:
                        default_storage.delete(saved)
                        if default_storage.exists(saved):
                            checks["storage_roundtrip"] = "error"
                    except Exception:
                        checks["storage_roundtrip"] = "error"
            task = None
            try:
                if settings.CELERY_TASK_ALWAYS_EAGER:
                    checks["worker_roundtrip"] = "error"
                else:
                    task = health_roundtrip.delay(nonce)
                    checks["worker_roundtrip"] = "ok" if task.get(timeout=10) == nonce else "error"
            except Exception:
                checks["worker_roundtrip"] = "error"
            finally:
                if task:
                    try:
                        task.forget()
                    except Exception:
                        checks["worker_roundtrip"] = "error"
        self.stdout.write(json.dumps(checks, sort_keys=True))
        if "error" in checks.values():
            raise CommandError("Service check failed. Inspect service connectivity; no credentials printed.")
