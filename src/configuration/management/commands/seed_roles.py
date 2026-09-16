from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Seed baseline least-privilege groups; user membership is never assigned automatically."

    @transaction.atomic
    def handle(self, *args, **options):
        # Only new groups get a baseline. Existing permissions are never silently
        # removed or escalated on a repeated seed.
        overview = Permission.objects.get(content_type__app_label="configuration", codename="view_siteconfiguration")
        for name in ("Support", "Product Admin", "Billing Operator"):
            group, created = Group.objects.get_or_create(name=name)
            if created:
                group.permissions.add(overview)
        self.stdout.write("Baseline role groups ready; no users assigned.")
