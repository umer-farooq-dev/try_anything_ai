from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_keys(**kwargs):
    from .services import sync_translation_keys

    sync_translation_keys()


class LocalizationConfig(AppConfig):
    name = "apps.localization"
    label = "localization"

    def ready(self):
        from functools import reduce
        from operator import or_

        from django.db.models import Q

        from . import translatable
        from .models import Translation, TranslationKey

        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_sync_keys, sender=self, dispatch_uid="localization.sync_translation_keys")

        def lookup(idents):
            pairs = [ident.partition(".") for ident in idents]
            return reduce(or_, (Q(namespace=ns, key=key) for ns, _, key in pairs), Q(pk__in=[]))

        translatable.register(
            translatable.Translatable(
                owner_type="ui",
                owner_model=TranslationKey,
                row_model=Translation,
                owner_field="translation_key",
                fields={"source_text": "value"},
                ident=lambda key: key.full_key,
                lookup=lookup,
            )
        )
