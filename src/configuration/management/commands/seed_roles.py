from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Seed baseline least-privilege groups; user membership is never assigned automatically."

    @transaction.atomic
    def handle(self, *args, **options):
        matrices = {
            "Support": {
                "view_siteconfiguration", "view_language", "view_currency", "view_translation",
                "view_translationkey", "view_currencyrate", "view_auditevent",
                "view_user",
            },
            "Product Admin": {
                "view_siteconfiguration", "change_siteconfiguration", "view_language", "add_language",
                "change_language", "view_translation", "add_translation", "change_translation",
                "view_translationkey", "add_translationkey", "change_translationkey", "view_currency", "view_currencyrate",
            },
            "Billing Operator": {
                "view_siteconfiguration", "view_currency", "add_currency", "change_currency",
                "view_currencyrate", "add_currencyrate", "change_currencyrate",
            },
        }
        for name, codenames in matrices.items():
            group, _ = Group.objects.get_or_create(name=name)
            permissions = Permission.objects.filter(codename__in=codenames)
            group.permissions.set(permissions)
        super_admin, _ = Group.objects.get_or_create(name="Super Admin")
        super_admin.permissions.set(Permission.objects.all())
        self.stdout.write("Baseline role groups ready; no users assigned.")
