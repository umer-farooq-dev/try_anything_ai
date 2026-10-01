from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_email_templates(**kwargs):
    from .services import sync_email_templates

    sync_email_templates()


class ContentConfig(AppConfig):
    name = "apps.content"
    label = "content"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_sync_email_templates, sender=self, dispatch_uid="content.sync_email_templates")
