from django.apps import AppConfig


class AffiliateConfig(AppConfig):
    name = "apps.affiliate"
    label = "affiliate"

    def ready(self):
        # catalog's public API asks for the Buy link through this hook (catalog never imports affiliate).
        from apps.catalog.links import register_redirect

        from .services import redirect_url

        register_redirect(redirect_url)
