from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed(**kwargs):
    from .services import settings_row

    settings_row()


class EngagementConfig(AppConfig):
    name = "apps.engagement"
    label = "engagement"

    def ready(self):
        from apps.catalog.services import register_product_merge
        from apps.core.subjects import register_subject_transfer

        from .services import move_product, transfer_subject_rows

        register_subject_transfer("engagement", transfer_subject_rows)
        register_product_merge("engagement", move_product)
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_seed, sender=self, dispatch_uid="engagement.seed")
