"""Write side of ingestion (ADR-011). Sources move only through SOURCE_STATES (docs/06); a source runs only
while `can_run` holds. Every staff change is audited."""

from decimal import Decimal
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from apps.core import crypto
from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.core.state import StateMachine
from apps.localization import selectors as l10n

from .adapters import ADAPTERS
from .enums import DeadLetterStatus, ShipScope, SourceStatus, SourceType
from .models import CategoryMapping, DeadLetterRecord, MerchantSource, SourcePolicy

S = SourceStatus
_ALL = set(S.values)
# docs/06 Merchant source; any → TAKEN_DOWN is the takedown workflow (P3-T11)
SOURCE_STATES = StateMachine(
    {
        S.PROPOSED: {S.POLICY_REVIEW, S.TAKEN_DOWN},
        S.POLICY_REVIEW: {S.ACTIVE, S.TAKEN_DOWN},
        S.ACTIVE: {S.PAUSED, S.DISABLED, S.TAKEN_DOWN},
        S.PAUSED: {S.ACTIVE, S.DISABLED, S.TAKEN_DOWN},
        S.DISABLED: {S.TAKEN_DOWN},
        S.TAKEN_DOWN: set(),
    },
    action_prefix="source",
)
# Console buttons by status; activation happens when a Super Admin approves the policy.
STAFF_MOVES: dict[str, list[str]] = {
    S.PROPOSED: [S.POLICY_REVIEW],
    S.ACTIVE: [S.PAUSED, S.DISABLED],
    S.PAUSED: [S.ACTIVE, S.DISABLED],
}
FEED_TYPES = (SourceType.AFFILIATE_FEED, SourceType.BRAND_API, SourceType.PARTNER_API)  # need an adapter
SCHEDULE_KEYS = {"price_minutes": 15, "new_arrivals_hours": 1, "full_hours": 1, "media_days": 1}  # key → minimum


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action, obj, actor, *, before=None, after=None, request=None):
    record_audit(
        action=action,
        target_type=obj._meta.label_lower,
        target_public_id=getattr(obj, "public_id", "") or getattr(getattr(obj, "source", None), "public_id", ""),
        actor=actor,
        before=before,
        after=after,
        request=request,
    )


def _hostnames(values: list[str]) -> list[str]:
    hosts = []
    for value in values:
        host = value.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        if host and ("." not in host or " " in host):
            raise _invalid("allowed_domains")
        if host:
            hosts.append(host)
    return sorted(set(hosts))


def validate_schedule(schedule: dict) -> dict:
    """ADR-011 minimum intervals; `price_minutes` below 15 is refused."""
    clean = {}
    for key, minimum in SCHEDULE_KEYS.items():
        value = schedule.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            raise _invalid(key, "below_minimum")
        clean[key] = value
    return clean


@transaction.atomic
def save_source(
    *,
    brand,
    name: str,
    type: str,  # noqa: A002 - the docs/04 field name
    base_url: str,
    allowed_domains: list[str],
    spider_name: str,
    adapter: str,
    js_rendered_patterns: list[str],
    schedule: dict,
    max_concurrency: int,
    download_delay_s: Decimal,
    stale_after_hours: int,
    price_change_alert_percent: Decimal,
    catalog_drop_alert_percent: Decimal,
    content_language: str,
    ship_scope: str,
    ship_countries: list[str],
    secret: str = "",
    clear_secret: bool = False,
    source: MerchantSource | None = None,
    actor=None,
    request=None,
) -> MerchantSource:
    """Create (status PROPOSED, with an empty policy) or edit. Politeness limits are enforced (ADR-011).

    `secret` is the feed/API key (ADR-031): encrypted, write-only; blank keeps the stored one. `{secret}` in the
    address is replaced by it at fetch time."""
    name = name.strip()
    if not name or brand is None:
        raise _invalid("name")
    if type not in SourceType.values:
        raise _invalid("type", "invalid_choice")
    if urlsplit(base_url).scheme != "https":
        raise _invalid("base_url", "https_required")
    if not 1 <= max_concurrency <= 2:
        raise _invalid("max_concurrency", "out_of_range")
    if download_delay_s < Decimal("2.0"):
        raise _invalid("download_delay_s", "below_minimum")
    if not 1 <= stale_after_hours <= 720:
        raise _invalid("stale_after_hours", "out_of_range")
    for field, value in (("price_change_alert_percent", price_change_alert_percent),
                         ("catalog_drop_alert_percent", catalog_drop_alert_percent)):  # fmt: skip
        if not Decimal(0) < value <= Decimal(100):
            raise _invalid(field, "out_of_range")
    if not l10n.language_exists(content_language):
        raise _invalid("content_language", "unknown_language")
    if ship_scope not in ShipScope.values:
        raise _invalid("ship_scope", "invalid_choice")
    countries = sorted({code.strip().upper() for code in ship_countries if code.strip()})
    if any(not l10n.country_exists(code) for code in countries):
        raise _invalid("ship_countries", "unknown_country")
    if ship_scope == ShipScope.LISTED and not countries:
        raise _invalid("ship_countries", "countries_required")
    adapter, spider_name, secret = adapter.strip(), spider_name.strip(), secret.strip()
    if type in FEED_TYPES and adapter not in ADAPTERS:
        raise _invalid("adapter", "unknown_adapter")
    if type == SourceType.ALLOWED_SCRAPE and not spider_name:
        raise _invalid("spider_name", "spider_required")
    keeps_secret = bool(source and source.credentials_encrypted) and not clear_secret
    if "{secret}" in base_url and not (secret or keeps_secret):
        raise _invalid("secret", "secret_required")
    domains = _hostnames(allowed_domains) or [urlsplit(base_url).hostname or ""]
    created = source is None
    source = source or MerchantSource()
    before = {"name": source.name, "type": source.type, "schedule": source.schedule}
    source.brand, source.name, source.type, source.base_url = brand, name, type, base_url
    source.allowed_domains, source.spider_name, source.adapter = domains, spider_name, adapter
    if secret:
        source.credentials_encrypted = crypto.encrypt(secret)
    elif clear_secret:
        source.credentials_encrypted = ""
    source.js_rendered_patterns = [pattern.strip() for pattern in js_rendered_patterns if pattern.strip()]
    source.schedule = validate_schedule(schedule)
    source.max_concurrency, source.download_delay_s = max_concurrency, download_delay_s
    source.stale_after_hours = stale_after_hours
    source.price_change_alert_percent = price_change_alert_percent
    source.catalog_drop_alert_percent = catalog_drop_alert_percent
    source.content_language, source.ship_scope, source.ship_countries = content_language, ship_scope, countries
    source.save()
    if created:
        SourcePolicy.objects.create(source=source)
    after = {
        "name": name,
        "type": type,
        "schedule": source.schedule,
        "credentials_changed": bool(secret or clear_secret),
    }
    _audit("source.created" if created else "source.saved", source, actor, before=before, after=after, request=request)
    return source


def move_source(*, source: MerchantSource, to: str, actor, reason: str = "", request=None) -> MerchantSource:
    """Staff buttons: submit for policy review, pause, resume, disable (docs/06)."""
    if to not in STAFF_MOVES.get(source.status, []):
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": source.status, "to": to})
    if to == S.ACTIVE and not policy_is_valid(source.policy):
        raise _invalid("policy", "not_approved")
    with transaction.atomic():
        SOURCE_STATES.transition(source, to, actor=actor, reason=reason, request=request)
        if to == S.PAUSED:
            source.paused_reason = reason[:200] or "staff"
        elif to == S.ACTIVE:
            source.paused_reason, source.consecutive_failures = "", 0
        source.save(update_fields=["paused_reason", "consecutive_failures", "updated_at"])
    return source


# --- Policy (facts by Product Admin, approval by Super Admin + re-auth)

POLICY_FACTS = (
    "robots_allows",
    "terms_url",
    "terms_summary",
    "catalog_display_allowed",
    "media_display_allowed",
    "media_store_allowed",
    "media_transform_allowed",
    "affiliate_program",
    "notes",
)


@transaction.atomic
def save_policy(*, source: MerchantSource, facts: dict, actor, request=None) -> SourcePolicy:
    """Edit the reviewed facts. Any change withdraws an approval: a changed policy must be approved again."""
    policy = SourcePolicy.objects.select_for_update().get(source=source)
    terms_url = facts.get("terms_url", "").strip()
    if terms_url and urlsplit(terms_url).scheme not in ("http", "https"):
        raise _invalid("terms_url")
    before = {name: getattr(policy, name) for name in POLICY_FACTS}
    for name in POLICY_FACTS:
        value = facts.get(name)
        setattr(policy, name, bool(value) if isinstance(before[name], bool) else str(value or "").strip())
    changed = before != {name: getattr(policy, name) for name in POLICY_FACTS}
    policy.robots_reviewed_at = timezone.now()
    if changed and policy.approved_at:
        policy.approved_at, policy.approved_by = None, None
    policy.save()
    _audit("source_policy.saved", source, actor, before=before, after=facts, request=request)
    return policy


@transaction.atomic
def approve_policy(*, source: MerchantSource, expires_at, actor, request=None) -> SourcePolicy:
    """Super Admin (+ re-auth in the console). A source waiting in POLICY_REVIEW becomes ACTIVE."""
    policy = SourcePolicy.objects.select_for_update().get(source=source)
    if not (policy.robots_allows or source.type != SourceType.ALLOWED_SCRAPE):
        raise _invalid("robots_allows", "required_for_scraping")
    if not policy.catalog_display_allowed:
        raise _invalid("catalog_display_allowed", "catalog_display_required")
    if expires_at is not None and expires_at <= timezone.now():
        raise _invalid("expires_at", "in_the_past")
    policy.approved_by, policy.approved_at, policy.expires_at = actor, timezone.now(), expires_at
    policy.save()
    _audit("source_policy.approved", source, actor, after={"expires_at": str(expires_at or "")}, request=request)
    if source.status == S.POLICY_REVIEW:
        SOURCE_STATES.transition(source, S.ACTIVE, actor=actor, reason="policy approved", request=request)
    return policy


def policy_is_valid(policy: SourcePolicy, *, now=None) -> bool:
    now = now or timezone.now()
    return bool(
        policy.approved_at and policy.catalog_display_allowed and (policy.expires_at is None or policy.expires_at > now)
    )


def can_run(source: MerchantSource) -> bool:
    """ADR-011: only ACTIVE sources with an approved, unexpired policy that allows catalog display."""
    return source.status == S.ACTIVE and policy_is_valid(source.policy)


# --- Category mappings and dead letters


def save_category_mapping(*, source: MerchantSource, source_category: str, category, actor, request=None):
    text = source_category.strip()
    if not text or category is None:
        raise _invalid("source_category")
    mapping, _ = CategoryMapping.objects.update_or_create(
        source=source, source_category=text, defaults={"category": category}
    )
    _audit("category_mapping.saved", source, actor, after={"source_category": text, "category": category.path},
           request=request)  # fmt: skip
    return mapping


def delete_category_mapping(*, mapping: CategoryMapping, actor, request=None) -> None:
    _audit("category_mapping.deleted", mapping.source, actor, before={"source_category": mapping.source_category},
           request=request)  # fmt: skip
    mapping.delete()


def close_dead_letter(*, record: DeadLetterRecord, status: str, actor, request=None) -> DeadLetterRecord:
    if status not in (DeadLetterStatus.RESOLVED, DeadLetterStatus.IGNORED) or record.status != DeadLetterStatus.OPEN:
        raise _invalid("status", "invalid_choice")
    record.status, record.resolved_by, record.resolved_at = status, actor, timezone.now()
    record.save(update_fields=["status", "resolved_by", "resolved_at", "updated_at"])
    _audit(f"dead_letter.{status.lower()}", record, actor, request=request)
    return record
