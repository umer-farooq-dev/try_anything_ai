"""Deployment smoke test (docs/11 §5): readiness probes, plus real round trips with --roundtrip."""

import secrets

from django.core.management.base import BaseCommand, CommandError

from apps.core import health, storage
from apps.core.tasks import health_roundtrip


class Command(BaseCommand):
    help = "Check database, cache, broker and storage; --roundtrip also runs a worker task and a storage write."

    def add_arguments(self, parser):
        parser.add_argument("--roundtrip", action="store_true", help="Queue a task and write/read/delete an object.")
        parser.add_argument("--timeout", type=int, default=30, help="Seconds to wait for the worker.")

    def handle(self, *args, roundtrip=False, timeout=30, **options):
        checks = health.readiness()
        if roundtrip:
            checks["worker"] = self._worker(timeout)
            checks["storage_write"] = self._storage_write()
        for name, state in checks.items():
            self.stdout.write(f"{name}: {state}")
        failed = [name for name, state in checks.items() if state != "ok"]
        if failed:
            raise CommandError(f"Unavailable: {', '.join(failed)}")

    def _worker(self, timeout):
        nonce = secrets.token_hex(8)
        try:
            return "ok" if health_roundtrip.delay(nonce).get(timeout=timeout) == nonce else "unavailable"
        except Exception:  # noqa: BLE001 - any failure is "unavailable"
            return "unavailable"

    def _storage_write(self):
        s3 = storage.client()
        bucket, key = storage.bucket_name("exports"), f"smoke/{secrets.token_hex(8)}.txt"
        try:
            s3.put_object(Bucket=bucket, Key=key, Body=b"ok")
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            s3.delete_object(Bucket=bucket, Key=key)
            return "ok" if body == b"ok" else "unavailable"
        except Exception:  # noqa: BLE001
            return "unavailable"
