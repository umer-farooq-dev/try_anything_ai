import pytest

from apps.catalog.models import Product, ProductTranslation
from apps.ingestion import services
from apps.localization import services as l10n_services
from apps.localization.models import Language, LocalizationSettings

pytestmark = pytest.mark.django_db


def test_P3_T14_imported_text_is_machine_translated_from_the_source_language(
    source, feed, django_capture_on_commit_callbacks
):
    Language.objects.create(code="fr", name="French", native_name="Français")
    Language.objects.create(code="de", name="German", native_name="Deutsch")
    l10n_services.invalidate_cache()
    with django_capture_on_commit_callbacks(execute=True):  # waffle refreshes its switch cache on commit
        l10n_services.save_machine_translation_config(
            provider="FAKE", api_key="", enabled=True, auto_publish=False, actor=None
        )
    LocalizationSettings.objects.filter(id=1).update(auto_publish_machine=True)
    source.content_language = "de"  # this shop writes German
    source.save()
    with django_capture_on_commit_callbacks(execute=True):
        services.run_source(source=source)
    product = Product.objects.get()
    rows = dict(ProductTranslation.objects.filter(product=product).values_list("language__code", "title"))
    assert rows == {"en": "[en] Aviator Classic", "fr": "[fr] Aviator Classic"}  # never into German, its own language
