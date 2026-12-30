"""ADR-040: one-off backfill of ProductMedia.view (FRONT / BACK / SIDE) for images imported before the detector
existed. Uses our stored copy when there is one, else downloads the image politely (same rules as the media task).
Staff-set views are left alone. `--all` re-checks images whose view is already known."""

from django.core.management.base import BaseCommand

from apps.catalog.enums import MediaView
from apps.catalog.models import ProductMedia
from apps.core import storage
from apps.ingestion import media


class Command(BaseCommand):
    help = "Detect front/back/side for product images (ADR-040)."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="also re-check images whose view is known")

    def handle(self, *args, **options):
        rows = ProductMedia.objects.filter(view_manual=False).order_by("id")
        if not options["all"]:
            rows = rows.filter(view=MediaView.UNKNOWN)
        counts: dict[str, int] = {}
        for item in rows.iterator():
            try:
                if item.object_key:
                    body = storage.client().get_object(Bucket=storage.bucket_name("public-assets"),
                                                       Key=item.object_key)["Body"].read()  # fmt: skip
                else:
                    body, _ = media.download(item.source_url, delay_s=1.0)
                view = media.read_image(body, url=item.source_url).view or MediaView.UNKNOWN
            except Exception as exc:  # noqa: BLE001 - one bad image must not stop the backfill
                counts["failed"] = counts.get("failed", 0) + 1
                self.stderr.write(f"{item.public_id}: {exc.__class__.__name__}")
                continue
            ProductMedia.objects.filter(pk=item.pk, view_manual=False).update(view=view)
            counts[view] = counts.get(view, 0) + 1
        self.stdout.write(f"views: {counts}")
