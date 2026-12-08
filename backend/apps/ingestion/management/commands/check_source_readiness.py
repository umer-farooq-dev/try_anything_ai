import json

from django.core.management.base import BaseCommand

from apps.ingestion import services
from apps.ingestion.models import MerchantSource


class Command(BaseCommand):
    help = "Report connector/policy/category readiness for every registered merchant source."

    def add_arguments(self, parser):
        parser.add_argument("--active-only", action="store_true", help="Only inspect ACTIVE sources.")

    def handle(self, *args, **options):
        rows = []
        sources = MerchantSource.objects.select_related("policy", "brand").order_by("brand__name", "name")
        if options["active_only"]:
            sources = sources.filter(status="ACTIVE")
        for source in sources:
            result = services.source_readiness(source)
            rows.append({"brand": source.brand.name, "source": source.public_id, "name": source.name, **result})
        self.stdout.write(json.dumps(rows, indent=2, sort_keys=True))
        if any(not row["ready"] for row in rows):
            raise SystemExit(1)
