"""Write side of content (ADR-026): pages and email templates, their translations, and sending email by key."""

from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.localization.enums import TranslationOrigin, TranslationStatus
from apps.localization.registry import placeholders
from apps.localization.services import request_translation, source_hash

from . import markdown, selectors
from .emails import EMAILS
from .enums import PageKind
from .models import ContentPage, ContentPageTranslation, EmailTemplate, EmailTemplateTranslation


def _audit(action, target_type, target, actor, after=None):
    record_audit(action=action, target_type=target_type, target_public_id=target, actor=actor, after=after)


def _hash(*parts: str) -> str:
    return source_hash("\n\x1f".join(parts))


# --- Translation rows (shared by pages and emails)


@transaction.atomic
def _save_row(model, owner_field: str, owner, language, fields: dict, digest: str, actor):
    row = model.objects.select_for_update().filter(**{owner_field: owner}, language=language).first()
    if row is None:
        row = model(**{owner_field: owner}, language=language, version=0)
    for name, value in fields.items():
        setattr(row, name, value)
    row.status, row.is_outdated, row.source_hash = TranslationStatus.DRAFT, False, digest
    row.origin = TranslationOrigin.MANUAL  # staff wrote or edited it: machine translation never replaces it
    row.version += 1
    row.save()
    return row


def _publish_row(row, actor):
    row.status, row.published_by, row.published_at = TranslationStatus.PUBLISHED, actor, timezone.now()
    row.save(update_fields=["status", "published_by", "published_at", "updated_at"])
    return row


# --- Pages


@transaction.atomic
def save_page(*, slug: str, kind: str, title: str, body: str, policy_version: str = "", page=None, actor=None):
    """Create (page=None) or edit the source text. LEGAL pages carry the policy version consent is recorded against."""
    slug = slugify(slug)
    if not slug or kind not in PageKind.values or not title.strip():
        raise DomainError("VALIDATION_ERROR", fields={"page": ["invalid"]})
    if kind == PageKind.LEGAL and not policy_version.strip():
        raise DomainError("VALIDATION_ERROR", fields={"policy_version": ["required_for_legal"]})
    same_slug = ContentPage.objects.filter(slug=slug)
    if page is not None:
        same_slug = same_slug.exclude(pk=page.pk)
    if same_slug.exists():
        raise DomainError("ALREADY_EXISTS", fields={"slug": ["already_exists"]})
    page = page or ContentPage()
    changed = (page.title, page.body) != (title.strip(), body)
    page.slug, page.kind, page.title, page.body = slug, kind, title.strip(), body
    page.policy_version = policy_version.strip() if kind == PageKind.LEGAL else ""
    page.save()
    if changed:
        page.translations.update(is_outdated=True)
        request_translation("page", [page.slug])
    _audit(
        "content_page.saved", "content.contentpage", page.slug, actor, {"kind": kind, "version": page.policy_version}
    )
    return page


def set_page_published(*, page: ContentPage, published: bool, actor=None) -> ContentPage:
    page.status = TranslationStatus.PUBLISHED if published else TranslationStatus.DRAFT
    page.save(update_fields=["status", "updated_at"])
    _audit(
        "content_page.published" if published else "content_page.unpublished", "content.contentpage", page.slug, actor
    )
    return page


def save_page_translation(*, page: ContentPage, language, title: str, body: str, actor=None):
    row = _save_row(
        ContentPageTranslation,
        "page",
        page,
        language,
        {"title": title.strip(), "body": body},
        _hash(page.title, page.body),
        actor,
    )
    _audit("content_page.translation_saved", "content.contentpage", f"{language.code}:{page.slug}", actor)
    return row


def publish_page_translation(*, row: ContentPageTranslation, actor=None):
    _audit("content_page.translation_published", "content.contentpage", f"{row.language.code}:{row.page.slug}", actor)
    return _publish_row(row, actor)


# --- Email templates


def sync_email_templates() -> int:
    """Seed missing templates from content/emails.py; keep staff wording, refresh declared placeholders."""
    for key, spec in EMAILS.items():
        template, created = EmailTemplate.objects.get_or_create(
            key=key, defaults={"subject": spec["subject"], "body": spec["body"], "placeholders": spec["placeholders"]}
        )
        if not created and template.placeholders != spec["placeholders"]:
            template.placeholders = spec["placeholders"]
            template.save(update_fields=["placeholders", "updated_at"])
    return len(EMAILS)


def _used(subject: str, body: str) -> list[str]:
    try:
        return sorted(set(placeholders(subject)) | set(placeholders(body)))
    except ValueError as exc:  # a lone "{" or "}"
        raise DomainError("VALIDATION_ERROR", fields={"body": ["invalid_braces"]}) from exc


@transaction.atomic
def save_email_template(*, template: EmailTemplate, subject: str, body: str, actor=None) -> EmailTemplate:
    if not subject.strip() or not body.strip():
        raise DomainError("VALIDATION_ERROR", fields={"template": ["invalid"]})
    if not set(_used(subject, body)) <= set(template.placeholders):
        raise DomainError("VALIDATION_ERROR", fields={"body": ["unknown_placeholder"]})
    changed = (template.subject, template.body) != (subject.strip(), body)
    template.subject, template.body = subject.strip(), body
    template.save(update_fields=["subject", "body", "updated_at"])
    if changed:
        template.translations.update(is_outdated=True)
        request_translation("email", [template.key])
    _audit("email_template.saved", "content.emailtemplate", template.key, actor)
    return template


def save_email_translation(*, template: EmailTemplate, language, subject: str, body: str, actor=None):
    fields = {"subject": subject.strip(), "body": body}
    row = _save_row(
        EmailTemplateTranslation, "template", template, language, fields, _hash(template.subject, template.body), actor
    )
    _audit("email_template.translation_saved", "content.emailtemplate", f"{language.code}:{template.key}", actor)
    return row


def publish_email_translation(*, row: EmailTemplateTranslation, actor=None):
    """ADR-026: publish is rejected when the translation's placeholders differ from the source text's."""
    if _used(row.subject, row.body) != _used(row.template.subject, row.template.body):
        raise DomainError(
            "VALIDATION_ERROR",
            fields={"body": ["placeholders_mismatch"]},
            details={"placeholders": _used(row.template.subject, row.template.body)},
        )
    _audit(
        "email_template.translation_published",
        "content.emailtemplate",
        f"{row.language.code}:{row.template.key}",
        actor,
    )
    return _publish_row(row, actor)


class _Values(dict):
    def __missing__(self, name):
        return "{" + name + "}"


def send_email(*, key: str, to: str, language: str, values: dict[str, str], links: tuple[str, ...] = ("link",)) -> None:
    """Send the EmailTemplate `key` in `language` (fallback: source text). Values are markdown-escaped except links.

    ponytail: sent in-request; moves to the `notifications` queue once a provider is chosen (OQ-6) — tokens must not
    sit in the broker, so the task will re-build links from public IDs.
    """
    subject, body = selectors.email_text(key, language)
    safe = _Values({name: value if name in links else markdown.escape(value) for name, value in values.items()})
    plain = _Values(values)
    text_body = body.format_map(plain)
    message = EmailMultiAlternatives(
        subject=subject.format_map(plain).replace("\n", " ").strip(), body=text_body, to=[to]
    )
    message.attach_alternative(markdown.render(body.format_map(safe)), "text/html")
    message.send()
