import pytest
from django.conf import settings
from django.test import Client

from apps.localization import services
from apps.localization.models import Language, TranslationKey

pytestmark = pytest.mark.django_db


@pytest.fixture
def french():
    return Language.objects.create(code="fr", name="French", native_name="Français")


def _publish(key, language, value):
    namespace, _, name = key.partition(".")
    row = services.save_translation(
        translation_key=TranslationKey.objects.get(namespace=namespace, key=name), language=language, value=value
    )
    services.publish_translation(translation=row)


def test_P1_T08_home_renders_pixio_shell_in_default_language(client):
    html = client.get("/").content.decode()
    assert '<html lang="en" dir="ltr">' in html
    assert "storefront/css/style.css" in html
    assert "Discover your style. Make it yours." in html
    assert '<link rel="canonical" href="http://testserver/">' in html
    assert 'hreflang="x-default"' in html


def test_P1_T08_stock_admin_is_absent(client):
    assert "django.contrib.admin" not in settings.INSTALLED_APPS
    assert client.get("/admin/").status_code == 404


def test_P1_T08_disabled_language_prefix_is_404(client, french):
    french.enabled = False
    french.save()
    assert client.get("/fr/").status_code == 404
    assert client.get("/de/").status_code == 404


def test_P1_T08_enabled_language_prefix_serves_translated_page(client, french):
    _publish("site.hero.title", french, "Découvrez votre style.")
    html = client.get("/fr/").content.decode()
    assert '<html lang="fr" dir="ltr">' in html
    assert "Découvrez votre style." in html
    assert 'hreflang="fr" href="http://testserver/fr/"' in html


def test_P1_T08_rtl_language_sets_dir(client):
    Language.objects.create(code="ar", name="Arabic", native_name="العربية", direction="RTL")
    assert 'dir="rtl"' in client.get("/ar/").content.decode()


def test_P1_T08_preferred_language_redirects_unprefixed_page(client, french):
    client.cookies["ta_lang"] = "fr"
    response = client.get("/")
    assert (response.status_code, response["Location"]) == (302, "/fr/")


def test_P1_T08_locale_switcher_sets_only_enabled_choices(french):
    client = Client(enforce_csrf_checks=False)
    response = client.post("/locale/", {"lang": "fr", "currency": "XXX", "country": "PK", "next": "/"})
    assert (response.status_code, response["Location"]) == (302, "/fr/")
    assert response.cookies["ta_lang"].value == "fr"
    assert response.cookies["ta_country"].value == "PK"
    assert "ta_currency" not in response.cookies
    assert response.cookies["ta_lang"]["httponly"]


def test_P1_T08_locale_switcher_refuses_offsite_next(client):
    response = client.post("/locale/", {"lang": "en", "next": "https://evil.example/"})
    assert response["Location"] == "/"


def test_P1_T08_switching_back_to_default_drops_the_prefix(client, french):
    response = client.post("/locale/", {"lang": "en", "next": "/fr/"})
    assert response["Location"] == "/"


def test_P1_T08_web_404_is_a_page_and_api_404_is_an_envelope(client):
    page = client.get("/no-such-page/")
    assert page.status_code == 404
    assert "Page not found" in page.content.decode()
    assert client.get("/api/v1/no-such-endpoint").json()["error"]["code"] == "NOT_FOUND"


def test_P2_exit_security_headers_are_set_on_every_page(client):
    response = client.get("/")
    csp = response["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "script-src 'self' 'wasm-unsafe-eval'" in csp
    assert "frame-ancestors 'none'" in csp
    script_src = next(part for part in csp.split(";") if part.strip().startswith("script-src"))
    assert "unsafe-inline" not in script_src and "unsafe-eval'" not in script_src.replace("wasm-unsafe-eval", "")
    # Inline styles only (docs/09 §4): the 3D viewer component sets them; they cannot run code.
    assert "style-src 'self' 'unsafe-inline'" in csp
    assert response["Permissions-Policy"] == "camera=(self), microphone=()"
