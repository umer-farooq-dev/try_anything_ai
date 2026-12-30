"""Write side of ingestion (ADR-011). Sources move only through SOURCE_STATES (docs/06); a source runs only
while `can_run` holds. Every staff change is audited."""

import hashlib
import io
import json
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlsplit

import structlog
from django.db import IntegrityError, transaction
from django.utils import timezone
from django_celery_beat.models import IntervalSchedule, PeriodicTask
from PIL import Image, ImageOps

from apps.catalog import selectors as catalog_selectors
from apps.catalog import services as catalog_services
from apps.catalog.enums import BrandStatus
from apps.core import crypto
from apps.core.exceptions import DomainError, RetryableError
from apps.core.locks import lock
from apps.core.services import record_audit
from apps.core.state import StateMachine
from apps.localization import selectors as l10n
from scrapers.middlewares import bucket
from scrapers.run import spider_names

from . import media
from .adapters import ADAPTERS, AdapterError, FeedResult, get_adapter
from .crawl import run_spider
from .enums import (
    AlertKind,
    DeadLetterReason,
    DeadLetterStatus,
    RunKind,
    RunStatus,
    ShipScope,
    SourceStatus,
    SourceType,
)
from .models import (
    CatalogAlert,
    CategoryMapping,
    DeadLetterRecord,
    ImportRun,
    ImportSnapshot,
    MerchantSource,
    SourcePolicy,
    SourceProductRecord,
)
from .normalizers import NormalizationError, normalize
from .schemas import RawProductItem

logger = structlog.get_logger("ingestion")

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
    if spider_name and spider_name not in spider_names():
        raise _invalid("spider_name", "unknown_spider")
    keeps_secret = bool(source and source.credentials_encrypted) and not clear_secret
    if "{secret}" in base_url and not (secret or keeps_secret):
        raise _invalid("secret", "secret_required")
    domains = _hostnames(allowed_domains) or [urlsplit(base_url).hostname or ""]
    created = source is None
    source = source or MerchantSource()
    before = {"name": source.name, "type": source.type, "schedule": source.schedule}
    source.brand, source.name, source.type, source.base_url = brand, name, type, base_url
    source.allowed_domains, source.spider_name, source.adapter = domains, spider_name, adapter
    source.connector_version = getattr(ADAPTERS.get(adapter), "version", "1") if adapter else "1"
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
    sync_schedules(source)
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
        sync_schedules(source)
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
    source.policy = policy  # the cached relation is stale now
    sync_schedules(source)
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
    source.policy = policy  # the cached relation is stale now
    sync_schedules(source)
    return policy


def policy_is_valid(policy: SourcePolicy, *, now=None) -> bool:
    now = now or timezone.now()
    return bool(
        policy.approved_at and policy.catalog_display_allowed and (policy.expires_at is None or policy.expires_at > now)
    )


def transform_allowed(product) -> bool:
    """ADR-011/013: 3D or VTON may derive from this product's images only if every source behind it allows
    media transformation under a valid policy."""
    ids = catalog_selectors.product_source_ids(product)
    policies = list(SourcePolicy.objects.filter(source_id__in=ids))
    return (
        bool(ids)
        and len(policies) == len(ids)
        and all(policy_is_valid(policy) and policy.media_transform_allowed for policy in policies)
    )


def fetch_image_jpeg(url: str) -> bytes:
    """One merchant image, SSRF-safe (media.download), re-encoded as JPEG (no EXIF/payload)."""
    body, status = media.download(url)
    if status != 200:
        raise media.MediaError(f"status_{status}")
    try:
        with Image.open(io.BytesIO(body), formats=media.FORMATS) as image:
            if image.width * image.height > media.MAX_PIXELS:
                raise media.MediaError("too_large")
            rgb = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise media.MediaError("not_an_image") from exc
    out = io.BytesIO()
    rgb.save(out, "JPEG", quality=92)
    return out.getvalue()


def can_run(source: MerchantSource) -> bool:
    """ADR-011: only ACTIVE sources with an approved, unexpired policy that allows catalog display."""
    return source.status == S.ACTIVE and policy_is_valid(source.policy)


def connector_for_source(source: MerchantSource) -> dict[str, str] | None:
    """Resolve existing source fields to one registered connector; no parallel connector path is allowed."""
    if source.adapter:
        adapter = ADAPTERS.get(source.adapter)
        return {"key": source.adapter, "kind": "FEED", "version": getattr(adapter, "version", "1")} if adapter else None
    if source.spider_name and source.spider_name in spider_names():
        return {"key": source.spider_name, "kind": "SCRAPE", "version": source.connector_version or "1"}
    return None


def source_readiness(source: MerchantSource) -> dict:
    """Launch evidence for one source: connector, policy, state and category mapping must be explicit."""
    reasons = []
    connector = connector_for_source(source)
    if connector is None:
        reasons.append("connector_unregistered")
    if source.status != S.ACTIVE:
        reasons.append("source_not_active")
    if not policy_is_valid(source.policy):
        reasons.append("policy_not_approved")
    if not CategoryMapping.objects.filter(source=source).exists():
        reasons.append("category_mapping_missing")
    return {"ready": not reasons, "reasons": reasons, "connector": connector}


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


# --- Import runs (docs/07 F5, ADR-011)

RUN_LOCK_TTL = 6 * 60 * 60


def _payload_hash(raw: RawProductItem) -> str:
    """What the source said, without when we fetched it: an identical re-fetch has the same hash."""
    payload = raw.model_dump(mode="json", exclude={"fetched_at"})
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def fetch(source: MerchantSource, kind: str = RunKind.FULL) -> FeedResult:
    """Feeds are read whole for every kind (conditional GET keeps repeats cheap); websites per `spider_config`."""
    if source.type == SourceType.ALLOWED_SCRAPE:
        return run_spider(source, kind)
    if source.type in FEED_TYPES:
        return get_adapter(source.adapter).fetch(source)
    return FeedResult()  # MANUAL: products arrive by upload, not by a run


def run_source(*, source: MerchantSource, kind: str = RunKind.FULL, task_id: str = "") -> ImportRun | None:
    """One import run. Returns None without any HTTP request when the source may not run or is already running."""
    if not can_run(source):
        logger.info("ingestion.run_skipped", source=source.public_id, reason="not_allowed")
        return None
    with lock(f"source:{source.public_id}", ttl=RUN_LOCK_TTL) as acquired:
        if not acquired:
            logger.info("ingestion.run_skipped", source=source.public_id, reason="locked")
            return None
        run = ImportRun.objects.create(
            source=source, kind=kind, status=RunStatus.RUNNING, started_at=timezone.now(), celery_task_id=task_id
        )
        try:
            feed = FeedResult() if kind == RunKind.MEDIA_HEALTH else fetch(source, kind)
            _store(run, source, feed)
            _fetch_media(run, source, every=kind == RunKind.MEDIA_HEALTH)
        except AdapterError as error:
            _finish(run, source, RunStatus.FAILED, error_summary=error.code)
        except RetryableError as error:
            _finish(run, source, RunStatus.FAILED, error_summary=f"retrying: {error}")
            raise
        except Exception as error:  # noqa: BLE001 - recorded on the run, then re-raised for Sentry
            _finish(run, source, RunStatus.FAILED, error_summary=type(error).__name__)
            raise
        else:
            failed = run.counts["dead_lettered"] > 0
            _finish(run, source, RunStatus.PARTIAL if failed else RunStatus.SUCCEEDED, cursor=feed.cursor)
            if kind == RunKind.FULL and not feed.not_modified:
                _catalog_drop(run, source)
            if not failed:
                _snapshot(run, source)
        return run


# --- Catalog alerts (ADR-028)


def _alert(source: MerchantSource, kind: str, *, run=None, offer=None, details=None) -> CatalogAlert | None:
    """One open alert per source, kind and offer: a repeat of an unacknowledged problem adds nothing."""
    if CatalogAlert.objects.filter(source=source, kind=kind, offer=offer, acknowledged_at=None).exists():
        return None
    alert = CatalogAlert.objects.create(source=source, run=run, kind=kind, offer=offer, details=details or {})
    logger.warning("ingestion.alert", source=source.public_id, kind=kind)
    return alert


def _catalog_drop(run: ImportRun, source: MerchantSource) -> None:
    """A full run that saw far fewer items than the previous full run (a half-empty or broken feed)."""
    previous = (
        ImportRun.objects.filter(source=source, kind=RunKind.FULL).exclude(pk=run.pk)
        .exclude(status=RunStatus.FAILED).order_by("-created_at", "-id").first()
    )  # fmt: skip
    before, now = (previous.counts.get("fetched", 0) if previous else 0), run.counts.get("fetched", 0)
    if before and (before - now) / before * 100 > source.catalog_drop_alert_percent:
        details = {"before": before, "now": now, "percent": round((before - now) / before * 100, 1)}
        _alert(source, AlertKind.CATALOG_DROP, run=run, details=details)


STALE_SOURCE_FACTOR = 2  # no good run for twice the full-import interval


def check_stale_sources(*, now=None) -> int:
    """Hourly: an active source whose last good run is older than 2 × its full interval raises SOURCE_STALE."""
    now, raised = now or timezone.now(), 0
    for source in MerchantSource.objects.filter(status=S.ACTIVE):
        last = (
            ImportRun.objects.filter(source=source).exclude(status=RunStatus.FAILED)
            .exclude(kind__in=(RunKind.ROLLBACK, RunKind.MEDIA_HEALTH)).order_by("-created_at").first()
        )  # fmt: skip
        since = last.created_at if last else source.created_at
        limit = timedelta(hours=source.schedule.get("full_hours", 24) * STALE_SOURCE_FACTOR)
        if now - since > limit:
            raised += _alert(source, AlertKind.SOURCE_STALE, details={"last_good_run": since.isoformat()}) is not None
    return raised


def acknowledge_alert(*, alert: CatalogAlert, actor, request=None) -> CatalogAlert:
    """Staff saw it. A PRICE_SPIKE's held offer is shown again with its new price."""
    if alert.acknowledged_at is not None:
        return alert
    alert.acknowledged_by, alert.acknowledged_at = actor, timezone.now()
    alert.save(update_fields=["acknowledged_by", "acknowledged_at", "updated_at"])
    if alert.kind == AlertKind.PRICE_SPIKE and alert.offer is not None:
        catalog_services.release_offer(offer=alert.offer)
    _audit("alert.acknowledged", alert.source, actor, after={"kind": alert.kind, "alert": alert.pk}, request=request)
    return alert


SNAPSHOTS_KEPT = 10  # ADR-028: latest 10 per source


def _snapshot(run: ImportRun, source: MerchantSource) -> ImportSnapshot:
    snapshot = ImportSnapshot.objects.create(
        source=source, run=run, state=catalog_selectors.source_state(source=source)
    )
    old = ImportSnapshot.objects.filter(source=source).values_list("pk", flat=True)[SNAPSHOTS_KEPT:]
    ImportSnapshot.objects.filter(pk__in=list(old)).delete()
    return snapshot


def rollback_to_snapshot(*, source: MerchantSource, snapshot: ImportSnapshot, actor, request=None) -> ImportRun:
    """ADR-028 last-good rollback: restore the snapshot in one transaction, as an ImportRun of kind ROLLBACK, and
    pause the source so the bad data is not imported again until staff resume it."""
    if snapshot.source_id != source.pk:
        raise _invalid("snapshot", "not_this_source")
    with lock(f"source:{source.public_id}", ttl=RUN_LOCK_TTL) as acquired:
        if not acquired:
            raise _invalid("source", "busy")
        with transaction.atomic():
            now = timezone.now()
            counts = catalog_services.restore_source_state(source=source, state=snapshot.state)
            run = ImportRun.objects.create(
                source=source, kind=RunKind.ROLLBACK, status=RunStatus.SUCCEEDED, started_at=now, finished_at=now,
            )  # fmt: skip
            run.counts.update(counts)
            run.save(update_fields=["counts", "updated_at"])
            if source.status == S.ACTIVE:
                move_source(source=source, to=S.PAUSED, actor=actor, reason="rolled back", request=request)
            _audit("source.rolled_back", source, actor, request=request,
                   after={"snapshot_run": snapshot.run.public_id, "rollback_run": run.public_id, **counts})  # fmt: skip
    return run


def _finish(run: ImportRun, source: MerchantSource, status: str, *, error_summary: str = "", cursor=None) -> None:
    run.status, run.finished_at, run.error_summary = status, timezone.now(), error_summary[:2000]
    run.save(update_fields=["status", "finished_at", "error_summary", "counts", "http_stats", "updated_at"])
    if status == RunStatus.FAILED:
        source.consecutive_failures += 1
    else:
        source.consecutive_failures = 0
        if cursor is not None:
            source.last_cursor = cursor or None
    source.save(update_fields=["consecutive_failures", "last_cursor", "updated_at"])
    source.last_health_status = (
        "GREEN" if status == RunStatus.SUCCEEDED else "AMBER" if status == RunStatus.PARTIAL else "RED"
    )
    source.last_health_detail = error_summary[:240]
    source.last_verified_at = timezone.now()
    source.save(update_fields=["last_health_status", "last_health_detail", "last_verified_at", "updated_at"])
    _auto_pause(run, source)


BLOCKED_RATIO = 0.2  # ADR-011: ≥ 20% 403/429 in a run …
MAX_FAILED_RUNS = 3  # … or 3 failed runs in a row → PAUSED + alert; never bypass


def _auto_pause(run: ImportRun, source: MerchantSource) -> None:
    total = sum(run.http_stats.values())
    blocked = run.http_stats.get("403", 0) + run.http_stats.get("429", 0)
    if total and blocked / total >= BLOCKED_RATIO:
        reason = f"auto: {round(100 * blocked / total)}% of requests refused (403/429)"
    elif source.consecutive_failures >= MAX_FAILED_RUNS:
        reason = f"auto: {source.consecutive_failures} failed runs in a row"
    else:
        return
    if source.status != S.ACTIVE:
        return
    SOURCE_STATES.transition(source, S.PAUSED, actor=None, reason=reason)
    source.paused_reason = reason[:200]
    source.save(update_fields=["paused_reason", "updated_at"])
    sync_schedules(source)
    details = {"reason": reason, "http_stats": run.http_stats, "failures": source.consecutive_failures}
    _alert(source, AlertKind.SOURCE_PAUSED, run=run, details=details)
    logger.warning("ingestion.source_paused", source=source.public_id, reason=reason)


def _store(run: ImportRun, source: MerchantSource, feed: FeedResult) -> None:
    counts = run.counts
    for name, value in feed.http_stats.items():
        run.http_stats[name] = run.http_stats.get(name, 0) + value
    counts["fetched"] = len(feed.items) + len(feed.invalid)
    counts["parsed"] = len(feed.items)
    for reference, problem in feed.invalid:
        DeadLetterRecord.objects.create(
            source=source, run=run, reason_code=DeadLetterReason.SCHEMA_INVALID, detail=f"{reference}: {problem}"
        )
        counts["dead_lettered"] += 1
    media_allowed = source.policy.media_display_allowed
    for raw in feed.items:
        counts[_store_item(run, source, raw, media_allowed)] += 1


def _store_item(run: ImportRun, source: MerchantSource, raw: RawProductItem, media_allowed: bool) -> str:
    """→ the counter to bump: created, updated, unchanged or dead_lettered."""
    digest = _payload_hash(raw)
    seen = SourceProductRecord.objects.filter(source=source, source_variant_id=raw.source_variant_id,
                                              payload_hash=digest).first()  # fmt: skip
    # Same payload as before: unchanged, unless it was dead-lettered then. A dead letter can come from our own
    # setup (e.g. a currency or category added since), so an unchanged item with an open dead letter is retried.
    retry = seen is not None and DeadLetterRecord.objects.filter(record=seen, status=DeadLetterStatus.OPEN).exists()
    if seen is not None and not retry:
        stale_product = catalog_services.confirm_offer(source=source, source_variant_id=raw.source_variant_id)
        if stale_product is not None:  # still listed, unchanged: a STALE product can come back
            catalog_services.evaluate_product(product=stale_product, policy_ok=policy_is_valid(source.policy))
        return "unchanged"
    previous = (
        SourceProductRecord.objects.filter(source=source, source_variant_id=raw.source_variant_id)
        .exclude(pk=seen.pk if seen else None).order_by("-created_at", "-id").first()
    )  # fmt: skip
    if seen is not None:
        record = seen
    else:
        payload = raw.model_dump(mode="json")
        try:
            with transaction.atomic():
                record = SourceProductRecord.objects.create(
                    source=source, run=run, source_product_id=raw.source_product_id,
                    source_variant_id=raw.source_variant_id, url=raw.url[:2000], payload=payload, payload_hash=digest,
                )  # fmt: skip
        except IntegrityError:
            return "unchanged"  # the same payload arrived twice in this feed
    try:
        item = normalize(source=source, raw=raw)
    except NormalizationError as error:
        if retry:  # still failing for the same reason: nothing changed, the open dead letter stays as it is
            return "unchanged"
        DeadLetterRecord.objects.create(
            source=source, run=run, record=record, reason_code=error.reason_code, detail=error.detail
        )
        return "dead_lettered"
    if retry:
        DeadLetterRecord.objects.filter(record=record, status=DeadLetterStatus.OPEN).update(
            status=DeadLetterStatus.RESOLVED, resolved_at=timezone.now(), updated_at=timezone.now()
        )
    sibling_variants = (
        SourceProductRecord.objects.filter(source=source, source_product_id=raw.source_product_id)
        .exclude(source_variant_id=raw.source_variant_id).values_list("source_variant_id", flat=True)
    )  # fmt: skip
    text = (previous.payload.get("title"), previous.payload.get("description")) if previous else None
    result = catalog_services.upsert_from_normalized(
        source=source,
        item=item,
        product=catalog_selectors.product_of_variants(source=source, source_variant_ids=list(sibling_variants)),
        text_changed=text != (raw.title, raw.description),
        media_allowed=media_allowed,
    )
    catalog_services.evaluate_product(product=result.product, policy_ok=policy_is_valid(source.policy))
    catalog_services.find_duplicates(product=result.product)
    if result.price_spike:
        spike = dict(result.price_spike)
        _alert(source, AlertKind.PRICE_SPIKE, run=run, offer=spike.pop("offer"), details=spike)
    return "created" if result.created else "updated"


def _fetch_media(run: ImportRun, source: MerchantSource, *, every: bool) -> None:
    """Download new images (or, for MEDIA_HEALTH, all of them): size, class and, if the policy allows storing,
    a re-encoded copy in public-assets. Images gone at the source are removed; products are re-scored."""
    counts, touched = run.counts, {}
    for item in catalog_selectors.source_media(source=source, pending_only=not every):
        try:
            body, status = media.download(item.source_url, delay_s=float(source.download_delay_s))
            image = media.read_image(body, url=item.source_url)
        except media.MediaError as error:
            _count_http(run, error.status)
            if error.code == "gone":
                catalog_services.drop_media(media=item)
                counts["media_removed"] += 1
                touched[item.product_id] = item.product
            else:
                counts["media_failed"] += 1
            continue
        except RetryableError:  # unreachable: try again on the next run
            counts["media_failed"] += 1
            continue
        _count_http(run, status)
        key = media.store_copy(item.public_id, image.jpeg) if source.policy.media_store_allowed else ""
        catalog_services.record_media_file(
            media=item, sha256=image.sha256, width=image.width, height=image.height,
            image_class=image.image_class, object_key=key, view=image.view,
        )  # fmt: skip
        counts["media_checked"] += 1
        touched[item.product_id] = item.product
    for product in touched.values():
        catalog_services.evaluate_product(product=product, policy_ok=policy_is_valid(source.policy))


def _count_http(run: ImportRun, status: int) -> None:
    if name := bucket(status):
        run.http_stats[name] = run.http_stats.get(name, 0) + 1


def request_run(*, source: MerchantSource, actor, request=None) -> None:
    """Console "Run now": queue a full run after commit (the ingestion queue, docs/11)."""
    if not can_run(source):
        raise _invalid("source", "cannot_run")
    from .tasks import sync_source

    transaction.on_commit(lambda: sync_source.delay(source.public_id, RunKind.FULL))
    _audit("source.run_requested", source, actor, request=request)


# --- Takedown (docs/07 F10) and archiving a brand's products: Partner Manager / Super Admin, + re-auth


def _takedown_facts(reason: str, evidence: str) -> tuple[str, str]:
    reason, evidence = reason.strip(), evidence.strip()
    if not reason:
        raise _invalid("reason", "reason_required")
    if not evidence:
        raise _invalid("evidence", "evidence_required")
    return reason[:500], evidence[:2000]


def take_down_source(*, source: MerchantSource, reason: str, evidence: str, actor, request=None) -> MerchantSource:
    """Final: the source never runs again, and a task archives all its products and revokes their images."""
    reason, evidence = _takedown_facts(reason, evidence)
    with transaction.atomic():
        SOURCE_STATES.transition(source, S.TAKEN_DOWN, actor=actor, reason=reason, request=request)
        source.paused_reason = f"takedown: {reason}"[:200]
        source.save(update_fields=["paused_reason", "updated_at"])
        sync_schedules(source)
        _audit("source.takedown_requested", source, actor, after={"reason": reason, "evidence": evidence},
               request=request)  # fmt: skip
        from .tasks import takedown_products

        public_id = source.public_id
        transaction.on_commit(lambda: takedown_products.delay(public_id))
    return source


def archive_taken_down(source: MerchantSource) -> int:
    """The takedown task: every product of the source ARCHIVED (reason TAKEN_DOWN), images revoked.
    Waits for a running import to finish (RetryableError → the task retries)."""
    with lock(f"source:{source.public_id}", ttl=RUN_LOCK_TTL) as acquired:
        if not acquired:
            raise RetryableError("source is importing")
        products = catalog_selectors.source_products(source=source)
        archived = catalog_services.archive_products(products=products, reason="takedown", taken_down=True)
        deleted = catalog_services.revoke_media(products=products)
    _audit("source.takedown_done", source, None, after={"archived": archived, "copies_deleted": deleted})
    logger.info("ingestion.takedown_done", source=source.public_id, archived=archived)
    return archived


def take_down_brand(*, brand, reason: str, evidence: str, actor, request=None) -> int:
    """F10 for a whole brand: brand TAKEN_DOWN (hidden at once) and every one of its sources taken down.
    → how many sources were taken down."""
    reason, evidence = _takedown_facts(reason, evidence)
    if brand.status == BrandStatus.TAKEN_DOWN:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": brand.status, "to": BrandStatus.TAKEN_DOWN})
    with transaction.atomic():
        catalog_services.take_down_brand(brand=brand, reason=reason, evidence=evidence, actor=actor, request=request)
        sources = list(MerchantSource.objects.filter(brand=brand).exclude(status=S.TAKEN_DOWN))
        for source in sources:
            take_down_source(source=source, reason=reason, evidence=evidence, actor=actor, request=request)
    return len(sources)


def archive_brand(*, brand, reason: str, actor, request=None) -> int:
    """A brand issue (Product Admin): archive all its products at once and pause its active sources so imports
    do not bring new ones. Reversible: staff restore products one by one and resume the sources. → archived."""
    reason = reason.strip()[:200]
    if not reason:
        raise _invalid("reason", "reason_required")
    with transaction.atomic():
        for source in MerchantSource.objects.filter(brand=brand, status=S.ACTIVE).select_related("policy"):
            move_source(source=source, to=S.PAUSED, actor=actor, reason=f"brand archived: {reason}", request=request)
    archived = catalog_services.archive_products(products=brand.products.all(), actor=actor, reason=reason)
    _audit("brand.products_archived", brand, actor, after={"reason": reason, "archived": archived}, request=request)
    return archived


# --- Beat schedules (P3-T07, ADR-007): one PeriodicTask per source and run kind, on only while the source can run

SCHEDULED_KINDS = {  # run kind → (schedule key, interval unit)
    RunKind.PRICE_DELTA: ("price_minutes", "minutes"),
    RunKind.NEW_ARRIVALS: ("new_arrivals_hours", "hours"),
    RunKind.FULL: ("full_hours", "hours"),
    RunKind.MEDIA_HEALTH: ("media_days", "days"),
}


def schedule_name(source: MerchantSource, kind: str) -> str:
    return f"ingestion.sync_source:{source.public_id}:{kind}"


def sync_schedules(source: MerchantSource) -> None:
    """Create/update the source's periodic runs from `source.schedule`; enabled exactly when `can_run`."""
    enabled = can_run(source)
    for kind, (key, period) in SCHEDULED_KINDS.items():
        interval, _ = IntervalSchedule.objects.get_or_create(every=source.schedule[key], period=period)
        PeriodicTask.objects.update_or_create(
            name=schedule_name(source, kind),
            defaults={
                "task": "ingestion.sync_source",
                "interval": interval,
                "args": json.dumps([source.public_id, kind]),
                "queue": "ingestion",
                "enabled": enabled,
            },
        )


# --- Scraping → official API migration (P11-T05)


def _url_key(url: str) -> str:
    parts = urlsplit(url or "")
    return f"{parts.netloc.lower().removeprefix('www.')}{parts.path.rstrip('/')}"


def migrate_source(*, source: MerchantSource, target: MerchantSource, actor, request=None) -> dict:
    """Moves a brand from `source` (e.g. scraping) to its official `target` source without changing any product
    or variant public id: the target's feed is read once, each old variant is matched by GTIN, then SKU, then
    product URL, and matched variants (with their offers) and the category mappings move to the target. Favorites
    and looks point at products, so they stay intact. The old source ends DISABLED with `migrated_to`. Unmatched
    old variants are returned for manual review; unmatched new items arrive as new products on the target's next
    run.

    The target must be the brand's PARTNER_API (or BRAND_API) source with an approved policy and no products yet
    (pause it right after approval so no import runs first)."""
    if source.pk == target.pk or target.brand_id != source.brand_id:
        raise _invalid("target", "other_brand")
    if target.type not in (SourceType.PARTNER_API, SourceType.BRAND_API):
        raise _invalid("target", "not_api")
    if source.status not in (S.ACTIVE, S.PAUSED) or target.status not in (S.ACTIVE, S.PAUSED):
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": source.status, "to": S.DISABLED})
    if not policy_is_valid(target.policy):
        raise _invalid("target", "policy_not_approved")
    if catalog_selectors.source_variants(source=target):
        raise _invalid("target", "target_has_products")
    with lock(f"source:{source.public_id}", ttl=RUN_LOCK_TTL) as old_free, \
            lock(f"source:{target.public_id}", ttl=RUN_LOCK_TTL) as new_free:  # fmt: skip
        if not (old_free and new_free):
            raise DomainError("CONFLICT", details={"reason": "source_importing"})
        try:
            items = fetch(target, RunKind.FULL).items
        except AdapterError as exc:
            raise DomainError("SERVICE_UNAVAILABLE", details={"reason": "target_fetch_failed"}) from exc
        by_gtin: dict[str, list[str]] = {}
        by_sku: dict[str, list[str]] = {}
        by_url: dict[str, list[str]] = {}
        for raw in items:
            for index, value in ((by_gtin, raw.gtin), (by_sku, raw.sku), (by_url, _url_key(raw.url))):
                if value:
                    index.setdefault(value, []).append(raw.source_variant_id)
        moves, taken, unmatched = [], set(), []
        for variant in catalog_selectors.source_variants(source=source):
            new_id = None
            for index, value in ((by_gtin, variant.gtin), (by_sku, variant.sku), (by_url, _url_key(variant.url))):
                candidates = [c for c in index.get(value, []) if c not in taken] if value else []
                if len(set(candidates)) == 1:  # ambiguous matches go to manual review
                    new_id = candidates[0]
                    break
            if new_id is None:
                unmatched.append({"variant": variant.public_id, "product": variant.product.public_id,
                                  "title": variant.product.title, "gtin": variant.gtin, "sku": variant.sku,
                                  "url": variant.url or ""})  # fmt: skip
            else:
                taken.add(new_id)
                moves.append((variant.pk, new_id))
        with transaction.atomic():
            catalog_services.repoint_variants(moves=moves, source=source, target=target)
            known = set(target.category_mappings.values_list("source_category", flat=True))
            CategoryMapping.objects.bulk_create(  # the new feed usually names categories the same way
                CategoryMapping(source=target, source_category=m.source_category, category_id=m.category_id)
                for m in source.category_mappings.exclude(source_category__in=known)
            )
            source.migrated_to = target
            source.save(update_fields=["migrated_to", "updated_at"])
            SOURCE_STATES.transition(source, S.DISABLED, actor=actor, reason=f"migrated to {target.public_id}",
                                     request=request)  # fmt: skip
            sync_schedules(source)
            result = {"matched": len(moves), "unmatched": unmatched,
                      "new_items": len({r.source_variant_id for r in items} - taken)}  # fmt: skip
            _audit("source.migrated", source, actor, after={"target": target.public_id, "matched": len(moves),
                                                            "unmatched": len(unmatched)}, request=request)  # fmt: skip
    return result


def revoke_partner_media(*, brand, actor, request=None) -> int:
    """A partner agreement ended (P11): the brand's official sources lose their media rights per policy — images
    hidden and stored copies deleted. → stored copies deleted."""
    deleted = 0
    for source in MerchantSource.objects.filter(brand=brand, type=SourceType.PARTNER_API).select_related("policy"):
        policy = source.policy
        before = {
            "media_display_allowed": policy.media_display_allowed,
            "media_store_allowed": policy.media_store_allowed,
        }
        policy.media_display_allowed = policy.media_store_allowed = policy.media_transform_allowed = False
        policy.save(update_fields=["media_display_allowed", "media_store_allowed", "media_transform_allowed",
                                   "updated_at"])  # fmt: skip
        deleted += catalog_services.revoke_media(products=catalog_selectors.source_products(source=source))
        _audit("source.media_rights_revoked", source, actor, before=before, after={"reason": "agreement_ended"},
               request=request)  # fmt: skip
    return deleted
