from django.apps import AppConfig
from django.db.models import Q
from django.db.models.signals import post_migrate


def _schedule_stale_check(**kwargs):
    """ADR-007: Beat's DatabaseScheduler reads PeriodicTask rows; seed the stale-offer check once."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    every_30_min, _ = IntervalSchedule.objects.get_or_create(every=30, period=IntervalSchedule.MINUTES)
    PeriodicTask.objects.get_or_create(
        name="catalog.mark_stale_offers", defaults={"task": "catalog.mark_stale_offers", "interval": every_30_min}
    )
    daily, _ = IntervalSchedule.objects.get_or_create(every=1, period=IntervalSchedule.DAYS)
    PeriodicTask.objects.get_or_create(
        name="catalog.find_duplicates", defaults={"task": "catalog.find_duplicates", "interval": daily}
    )


class CatalogConfig(AppConfig):
    name = "apps.catalog"
    label = "catalog"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_schedule_stale_check, sender=self, dispatch_uid="catalog.schedule_stale_check")
        _register_translatables()


def _product_language(product) -> str | None:
    """Imported text is in its source's content language (ADR-026)."""
    variant = product.variants.select_related("source").first()
    return variant.source.content_language if variant else None


def _register_translatables():
    """Brands, categories and products in machine translation, the review queue and translation tabs (F11)."""
    from apps.localization.translatable import Translatable, register

    from . import services
    from .models import Brand, BrandTranslation, Category, CategoryTranslation, Product, ProductTranslation

    register(Translatable(
        owner_type="brand", owner_model=Brand, row_model=BrandTranslation, owner_field="brand",
        fields={"name": "name", "description": "description"}, ident=lambda brand: brand.public_id,
        lookup=lambda ids: Q(public_id__in=ids), on_change=lambda brand: services.refresh_search(brand=brand),
    ))  # fmt: skip
    register(Translatable(
        owner_type="category", owner_model=Category, row_model=CategoryTranslation, owner_field="category",
        fields={"name": "name"}, ident=lambda category: category.public_id, lookup=lambda ids: Q(public_id__in=ids),
        on_change=lambda category: services.refresh_search(category=category),
    ))  # fmt: skip
    register(Translatable(
        owner_type="product", owner_model=Product, row_model=ProductTranslation, owner_field="product",
        fields={"title": "title", "description": "description"}, ident=lambda product: product.public_id,
        lookup=lambda ids: Q(public_id__in=ids), source_language=_product_language,
        on_change=lambda product: services.refresh_search(product_ids=[product.pk]),
    ))  # fmt: skip
