from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Seed baseline least-privilege groups; user membership is never assigned automatically."

    @transaction.atomic
    def handle(self, *args, **options):
        matrices = {
            "Support": {
                "configuration": {
                    "view_siteconfiguration", "view_language", "view_currency", "view_translation",
                    "view_translationkey", "view_currencyrate", "view_auditevent",
                },
                "accounts": {"view_user"},
                "catalog": {"view_merchantsource", "view_importrun", "view_sourceproductrecord"},
            },
            "Product Admin": {
                "configuration": {
                    "view_siteconfiguration", "change_siteconfiguration", "view_language", "add_language",
                    "change_language", "view_translation", "add_translation", "change_translation",
                    "view_translationkey", "add_translationkey", "change_translationkey", "view_currency", "view_currencyrate",
                },
                "catalog": {
                    "view_brand", "add_brand", "change_brand", "view_category", "add_category", "change_category",
                    "view_merchantsource", "add_merchantsource", "change_merchantsource", "manage_source", "view_importrun",
                    "view_sourceproductrecord", "view_product", "add_product", "change_product", "view_variant", "change_variant",
                    "view_offer", "change_offer", "view_productmedia", "change_productmedia", "view_tryonasset", "change_tryonasset",
                    "view_assetversion", "change_assetversion", "view_qareview", "add_qareview", "change_qareview",
                },
            },
            "Billing Operator": {
                "configuration": {
                    "view_siteconfiguration", "view_currency", "add_currency", "change_currency",
                    "view_currencyrate", "add_currencyrate", "change_currencyrate",
                },
            },
        }
        for name, app_permissions in matrices.items():
            group, _ = Group.objects.get_or_create(name=name)
            permissions = Permission.objects.none()
            for app_label, codenames in app_permissions.items():
                permissions |= Permission.objects.filter(content_type__app_label=app_label, codename__in=codenames)
            group.permissions.set(permissions)
        super_admin, _ = Group.objects.get_or_create(name="Super Admin")
        super_admin.permissions.set(Permission.objects.all())
        self.stdout.write("Baseline role groups ready; no users assigned.")
