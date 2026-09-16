from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Provision development media directory or local emulator bucket only."

    def handle(self, *args, **options):
        if settings.ENVIRONMENT != "local":
            raise CommandError("Production storage must be provisioned by deployment tooling.")
        if settings.USE_S3:
            from urllib.parse import urlparse

            endpoint = settings.STORAGES["default"]["OPTIONS"]["endpoint_url"]
            if urlparse(endpoint or "").hostname not in {"127.0.0.1", "localhost", "storage"}:
                raise CommandError("Only local emulator endpoints may be provisioned by this command.")
            client = default_storage.connection.meta.client
            client.create_bucket(Bucket=settings.S3_BUCKET_NAME)
        else:
            Path(settings.MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
        self.stdout.write("Local storage ready.")
