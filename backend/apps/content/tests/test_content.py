import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import EmailMultiAlternatives

from apps.content import services
from apps.content.emails import EMAILS
from apps.content.models import EmailTemplate
from apps.core.exceptions import DomainError
from apps.localization import services as l10n_services
from apps.localization.models import Language

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


@pytest.fixture
def french():
    language = Language.objects.create(code="fr", name="French", native_name="Français")
    l10n_services.invalidate_cache()
    return language


def test_P2_T15_every_declared_email_is_seeded_on_migrate():
    assert set(EmailTemplate.objects.values_list("key", flat=True)) == set(EMAILS)


def test_P2_T15_verification_email_uses_the_recipients_language(client, french):
    template = EmailTemplate.objects.get(key="account.verify_email")
    row = services.save_email_translation(
        template=template,
        language=french,
        subject="Confirmez votre adresse e-mail",
        body="Bonjour {name},\n\n[Confirmer]({link}) pour {site_name}.",
    )
    services.publish_email_translation(row=row)
    ada = User.objects.create_user("ada@example.com", password=PASSWORD, locale="fr", display_name="Ada")
    bob = User.objects.create_user("bob@example.com", password=PASSWORD)
    from allauth.account.models import EmailAddress

    for user in (ada, bob):
        EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=False)
        client.force_login(user)
        client.post("/accounts/email/", {"action_send": "", "email": user.email})
    french_mail, english_mail = mail.outbox[-2], mail.outbox[-1]
    assert french_mail.subject == "Confirmez votre adresse e-mail" and "Bonjour Ada" in french_mail.body
    assert re.search(r"/accounts/confirm-email/[^/]+/", str(french_mail.body))
    assert english_mail.subject == "Confirm your email address"  # no locale → default language source
    html = _html(english_mail)
    assert '<a href="http://testserver/accounts/confirm-email/' in html


def test_P2_T15_password_reset_mail_comes_from_the_template(client):
    User.objects.create_user("ada@example.com", password=PASSWORD)
    client.post("/accounts/password/reset/", {"email": "ada@example.com"})
    assert mail.outbox[-1].subject == "Reset your password"


def test_P2_T15_user_values_cannot_inject_links_into_email_html(client):
    services.send_email(
        key="security.password_changed",
        to="ada@example.com",
        language="en",
        values={"name": "[click](https://evil.example) <b>x</b>", "site_name": "TryAnything AI"},
    )
    html = _html(mail.outbox[-1])
    assert not re.findall(r"<a ", html) and "<b>" not in html  # the name stays text: no link, no tags


def test_P2_T15_email_translation_with_wrong_placeholders_is_not_published(french):
    template = EmailTemplate.objects.get(key="account.verify_email")
    row = services.save_email_translation(template=template, language=french, subject="Sujet", body="Pas de lien")
    with pytest.raises(DomainError):
        services.publish_email_translation(row=row)
    row.refresh_from_db()
    assert row.status == "DRAFT"
    with pytest.raises(DomainError):
        services.save_email_template(template=template, subject="Hi", body="{password}")  # undeclared placeholder


def test_P2_T15_markdown_cannot_inject_script_or_javascript_links(client):
    page = services.save_page(
        slug="about",
        kind="INFO",
        title="About",
        body="Hello <script>alert(1)</script>\n\n[bad](javascript:alert(1)) [good](https://example.com)",
    )
    services.set_page_published(page=page, published=True)
    html = client.get("/pages/about/").content.decode()
    assert "<script>alert(1)</script>" not in html and 'href="javascript:' not in html
    assert '<a href="https://example.com">good</a>' in html


def test_P2_T15_unpublished_pages_are_404_and_translations_follow_the_language(client, french):
    page = services.save_page(slug="about", kind="INFO", title="About", body="English text")
    assert client.get("/pages/about/").status_code == 404
    services.set_page_published(page=page, published=True)
    row = services.save_page_translation(page=page, language=french, title="À propos", body="Texte français")
    services.publish_page_translation(row=row)
    french.enabled = True
    french.save()
    l10n_services.invalidate_cache()
    assert "Texte français" in client.get("/fr/pages/about/").content.decode()
    services.save_page(slug="about", kind="INFO", title="About", body="Changed English", page=page)
    row.refresh_from_db()
    assert row.is_outdated  # the source changed


def test_P2_T16_changed_pages_are_machine_translated_but_legal_ones_wait_for_review(
    french, django_capture_on_commit_callbacks
):
    l10n_services.save_machine_translation_config(
        provider="FAKE", api_key="", enabled=True, auto_publish=True, actor=None
    )
    with django_capture_on_commit_callbacks(execute=True):
        about = services.save_page(slug="about", kind="INFO", title="About", body="Hello")
        terms = services.save_page(slug="terms", kind="LEGAL", title="Terms", body="Rules", policy_version="1")
    about_fr, terms_fr = about.translations.get(language=french), terms.translations.get(language=french)
    assert (about_fr.title, about_fr.origin, about_fr.status) == ("[fr] About", "MACHINE", "PUBLISHED")
    assert (terms_fr.body, terms_fr.status) == ("[fr] Rules", "DRAFT")  # legal text: always staff-reviewed

    services.publish_page_translation(
        row=services.save_page_translation(page=about, language=french, title="À propos", body="Bonjour")
    )
    with django_capture_on_commit_callbacks(execute=True):
        services.save_page(slug="about", kind="INFO", title="About", body="Hello again", page=about)
    about_fr.refresh_from_db()
    assert (about_fr.origin, about_fr.body, about_fr.is_outdated) == ("MANUAL", "Bonjour", True)  # never overwritten


def _html(message) -> str:
    assert isinstance(message, EmailMultiAlternatives)
    return str(message.alternatives[0][0])


def test_P4_T07_seed_content_pages_creates_missing_drafts_once():
    from django.core.management import call_command

    from apps.content.models import ContentPage

    call_command("seed_content_pages")
    ContentPage.objects.filter(slug="bot").update(title="Edited by staff")
    call_command("seed_content_pages")
    slugs = ["terms", "privacy", "cookies", "affiliate-disclosure", "refund", "bot"]
    pages = ContentPage.objects.filter(slug__in=slugs)
    assert pages.count() == 6 and set(pages.values_list("status", flat=True)) == {"DRAFT"}
    assert ContentPage.objects.get(slug="bot").title == "Edited by staff"  # never overwritten
