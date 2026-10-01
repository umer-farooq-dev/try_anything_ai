from django.apps import AppConfig
from django.db.models import Q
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

        from apps.localization.translatable import Translatable, register

        from .enums import PageKind
        from .models import ContentPage, ContentPageTranslation, EmailTemplate, EmailTemplateTranslation

        register(
            Translatable(
                owner_type="page",
                owner_model=ContentPage,
                row_model=ContentPageTranslation,
                owner_field="page",
                fields={"title": "title", "body": "body"},
                ident=lambda page: page.slug,
                lookup=lambda slugs: Q(slug__in=slugs),
                auto_publish=lambda page: page.kind != PageKind.LEGAL,  # legal text is always reviewed by staff
            )
        )
        register(
            Translatable(
                owner_type="email",
                owner_model=EmailTemplate,
                row_model=EmailTemplateTranslation,
                owner_field="template",
                fields={"subject": "subject", "body": "body"},
                ident=lambda template: template.key,
                lookup=lambda keys: Q(key__in=keys),
            )
        )
