from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_roles(**kwargs):
    from .services import sync_roles

    sync_roles()


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2). Runs after every app's migrate so
        # permissions of apps migrated later are picked up too; the sync is idempotent.
        post_migrate.connect(_sync_roles, dispatch_uid="accounts.sync_roles")
