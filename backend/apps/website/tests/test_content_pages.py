"""P4-T07: content pages (legal, info, /bot/) in the viewer's language + the analytics consent banner."""

import pytest

from apps.accounts.enums import ConsentPurpose
from apps.accounts.models import ConsentPolicy
from apps.content import services
from apps.content.enums import PageKind
from apps.localization import services as l10n_services
from apps.localization.models import Language

pytestmark = pytest.mark.django_db


@pytest.fixture
def pages():
    french = Language.objects.create(code="fr", name="French", native_name="Français")
    l10n_services.invalidate_cache()
    terms = services.save_page(
        slug="terms", kind=PageKind.LEGAL, title="Terms", body="You must be 18+.", policy_version="1"
    )
    services.set_page_published(page=terms, published=True)
    row = services.save_page_translation(
        page=terms, language=french, title="Conditions", body="Vous devez avoir 18 ans."
    )
    services.publish_page_translation(row=row)
    bot = services.save_page(slug="bot", kind=PageKind.INFO, title="Our crawler", body="Contact us for removal.")
    services.set_page_published(page=bot, published=True)
    services.save_page(slug="draft", kind=PageKind.INFO, title="Draft page", body="x")
    return terms


def test_P4_T07_pages_render_in_the_viewer_language_and_link_from_the_footer(client, pages):
    home = client.get("/").content.decode()
    assert 'href="/pages/terms/"' in home and "Our crawler" in home and "Draft page" not in home
    assert "Vous devez avoir 18 ans." in client.get("/fr/pages/terms/").content.decode()
    assert "Contact us for removal." in client.get("/bot/").content.decode()
    assert client.get("/pages/draft/").status_code == 404


def test_P4_T07_pages_api_returns_the_published_page(client, pages):
    body = client.get("/api/v1/pages/terms", HTTP_ACCEPT_LANGUAGE="fr").json()
    assert (body["title"], body["policy_version"]) == ("Conditions", "1")
    assert client.get("/api/v1/pages/draft").status_code == 404
    links = client.get("/api/v1/pages", HTTP_ACCEPT_LANGUAGE="fr").json()
    assert {"slug": "terms", "title": "Conditions"} in links and all(link["slug"] != "draft" for link in links)


def test_P4_T07_analytics_banner_shows_until_answered(client, pages):
    assert "data-cookie-banner" not in client.get("/").content.decode()  # no policy published → nothing to ask
    ConsentPolicy.objects.create(purpose=ConsentPurpose.ANALYTICS, version="2026-10")
    assert "data-cookie-banner" in client.get("/").content.decode()
    client.post("/api/v1/guest/session", {}, content_type="application/json")
    answer = {"purpose": "ANALYTICS", "granted": False, "policy_version": ""}
    assert client.post("/api/v1/me/consents", answer, content_type="application/json").status_code == 201
    assert "data-cookie-banner" not in client.get("/").content.decode()  # "essential only" is an answer too
