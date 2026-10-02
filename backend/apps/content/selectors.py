"""Read side of content: published pages and email text in a language (fallback: the source text)."""

from apps.localization.enums import TranslationStatus

from . import markdown
from .models import ContentPage, ContentPageTranslation, EmailTemplate, EmailTemplateTranslation


def email_text(key: str, language: str) -> tuple[str, str]:
    template = EmailTemplate.objects.get(key=key)
    row = EmailTemplateTranslation.objects.filter(
        template=template, language__code=language, status=TranslationStatus.PUBLISHED
    ).first()
    return (row.subject, row.body) if row else (template.subject, template.body)


def published_page(slug: str, language: str) -> dict | None:
    """{slug, title, body_html, policy_version} for a PUBLISHED page; None otherwise (docs/05 §2.5 shape)."""
    page = ContentPage.objects.filter(slug=slug, status=TranslationStatus.PUBLISHED).first()
    if page is None:
        return None
    row = ContentPageTranslation.objects.filter(
        page=page, language__code=language, status=TranslationStatus.PUBLISHED
    ).first()
    title, body = (row.title, row.body) if row else (page.title, page.body)
    return {
        "slug": page.slug,
        "title": title,
        "body_html": markdown.render(body),
        "policy_version": page.policy_version,
    }


def page_links(language: str) -> list[dict]:
    """Footer links: every PUBLISHED page as {slug, title} in the language (fallback: source title)."""
    pages = list(ContentPage.objects.filter(status=TranslationStatus.PUBLISHED).order_by("kind", "slug"))
    titles = dict(
        ContentPageTranslation.objects.filter(
            page__in=pages, language__code=language, status=TranslationStatus.PUBLISHED
        ).values_list("page_id", "title")
    )
    return [{"slug": page.slug, "title": titles.get(page.pk, page.title)} for page in pages]


# --- Control console


def console_pages():
    return ContentPage.objects.order_by("kind", "slug")


def console_email_templates():
    return EmailTemplate.objects.order_by("key")


def page_translation(page, language) -> ContentPageTranslation | None:
    return (
        ContentPageTranslation.objects.filter(page=page, language=language).select_related("language", "page").first()
    )


def email_translation(template, language) -> EmailTemplateTranslation | None:
    return (
        EmailTemplateTranslation.objects.filter(template=template, language=language)
        .select_related("language", "template")
        .first()
    )
