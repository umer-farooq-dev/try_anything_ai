import json

from django.db import transaction

from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.localization.enums import TranslationStatus

from .models import NavigationMenu, PageLayout, SiteIdentity


def _json_array(value, field):
    try:
        value = json.loads(value)
    except (TypeError, ValueError):
        raise DomainError("VALIDATION_ERROR", fields={field: ["invalid_json"]}) from None
    if not isinstance(value, list):
        raise DomainError("VALIDATION_ERROR", fields={field: ["must_be_array"]})
    return value


@transaction.atomic
def save_identity(*, actor=None, **values):
    row, _ = SiteIdentity.objects.select_for_update().get_or_create(pk=1)
    for key, value in values.items():
        setattr(row, key, value.strip() if isinstance(value, str) else value)
    row.content_version += 1
    row.save()
    record_audit(action="site_identity.updated", target_type="content.siteidentity", target_public_id="1", actor=actor)
    return row


@transaction.atomic
def save_navigation(*, location, version, items_json, actor=None, publish=False):
    items = _json_array(items_json, "items_json")
    row, _ = NavigationMenu.objects.get_or_create(location=location.strip(), version=version)
    row.items = items
    row.status = TranslationStatus.PUBLISHED if publish else TranslationStatus.DRAFT
    row.content_version += 1
    row.save()
    record_audit(
        action="site_navigation.published" if publish else "site_navigation.saved",
        target_type="content.navigationmenu",
        target_public_id=f"{row.location}:{row.version}",
        actor=actor,
    )
    return row


@transaction.atomic
def save_layout(*, slug, version, sections_json, actor=None, publish=False):
    sections = _json_array(sections_json, "sections_json")
    row, _ = PageLayout.objects.get_or_create(slug=slug.strip(), version=version)
    row.sections = sections
    row.status = TranslationStatus.PUBLISHED if publish else TranslationStatus.DRAFT
    row.content_version += 1
    row.save()
    record_audit(
        action="site_layout.published" if publish else "site_layout.saved",
        target_type="content.pagelayout",
        target_public_id=f"{row.slug}:{row.version}",
        actor=actor,
    )
    return row
