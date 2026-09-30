from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_keys(**kwargs):
    from .services import sync_translation_keys

    sync_translation_keys()


class LocalizationConfig(AppConfig):
    name = "apps.localization"
    label = "localization"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_sync_keys, sender=self, dispatch_uid="localization.sync_translation_keys")
