import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.text import slugify

from src.catalog.models import (
    Brand,
    Category,
    ImportRun,
    MerchantSource,
    Offer,
    Product,
    SourceProductRecord,
    Variant,
)
from src.configuration.audit import AuditEvent
from src.configuration.models import Currency


@dataclass(frozen=True)
class IngestionResult:
    import_run_id: int
    received: int
    created: int
    updated: int
    rejected: int


def payload_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _required_string(payload: dict, key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({key: "This normalized source value is required."})
    return value.strip()


def _upsert_record(source: MerchantSource, import_run: ImportRun, payload: dict) -> tuple[bool, bool]:
    external_id = _required_string(payload, "external_id")
    digest = payload_hash(payload)
    record, created = SourceProductRecord.objects.get_or_create(
        source=source,
        external_id=external_id,
        content_hash=digest,
        defaults={"import_run": import_run, "payload": payload},
    )
    if not created:
        return False, False

    try:
        product_data = payload["product"]
        variant_data = payload["variant"]
        offer_data = payload["offer"]
        brand_name = _required_string(product_data, "brand_name")
        category_name = _required_string(product_data, "category_name")
        product_name = _required_string(product_data, "name")
        product_slug = _required_string(product_data, "slug")
        source_sku = _required_string(variant_data, "source_sku")
        offer_external_id = _required_string(offer_data, "external_offer_id")
        currency_code = _required_string(offer_data, "currency").upper()
        affiliate_url = _required_string(offer_data, "affiliate_url")
        price = Decimal(str(offer_data["original_price"]))
        if price < 0:
            raise ValidationError({"original_price": "Price cannot be negative."})
        currency = Currency.objects.get(code=currency_code, enabled=True)
    except (KeyError, InvalidOperation, Currency.DoesNotExist, TypeError, ValidationError) as exc:
        record.review_status = SourceProductRecord.ReviewStatus.DEAD_LETTER
        record.rejection_reason = str(exc)
        record.save(update_fields=["review_status", "rejection_reason"])
        return True, False

    brand, _ = Brand.objects.get_or_create(
        slug=slugify(product_data.get("brand_slug") or brand_name), defaults={"name": brand_name},
    )
    category, _ = Category.objects.get_or_create(
        slug=slugify(product_data.get("category_slug") or category_name), defaults={"name": category_name},
    )
    product, product_created = Product.objects.update_or_create(
        slug=slugify(product_slug),
        defaults={
            "brand": brand,
            "category": category,
            "primary_source": source,
            "name": product_name,
            "description": str(product_data.get("description", "")),
        },
    )
    variant, variant_created = Variant.objects.update_or_create(
        source=source,
        source_sku=source_sku,
        defaults={
            "product": product,
            "name": str(variant_data.get("name", "")),
            "color": str(variant_data.get("color", "")),
            "size": str(variant_data.get("size", "")),
            "attributes": variant_data.get("attributes", {}),
        },
    )
    offer, offer_created = Offer.objects.update_or_create(
        source=source,
        external_offer_id=offer_external_id,
        defaults={
            "variant": variant,
            "original_price": price,
            "currency": currency,
            "affiliate_url": affiliate_url,
            "in_stock": bool(offer_data.get("in_stock", True)),
        },
    )
    offer.full_clean()
    record.product = product
    record.variant = variant
    record.review_status = SourceProductRecord.ReviewStatus.ACCEPTED
    record.save(update_fields=["product", "variant", "review_status"])
    return True, product_created or variant_created or offer_created


def ingest_normalized_records(source_id: int, records: Iterable[dict], *, actor_id: str = "") -> IngestionResult:
    """Ingest adapter-normalized data atomically; invalid rows become reviewable dead letters."""
    with transaction.atomic():
        source = MerchantSource.objects.select_for_update().get(pk=source_id)
        if not source.enabled:
            raise ValidationError("This merchant source is disabled.")
        import_run = ImportRun.objects.create(source=source, status=ImportRun.Status.RUNNING)
        received = created = updated = rejected = 0
        for payload in records:
            received += 1
            with transaction.atomic():
                processed, was_created = _upsert_record(source, import_run, payload)
                if not processed:
                    continue
                record = SourceProductRecord.objects.get(
                    source=source, external_id=payload.get("external_id", ""), content_hash=payload_hash(payload),
                )
                if record.review_status == SourceProductRecord.ReviewStatus.DEAD_LETTER:
                    rejected += 1
                elif was_created:
                    created += 1
                else:
                    updated += 1
        import_run.received_count = received
        import_run.created_count = created
        import_run.updated_count = updated
        import_run.rejected_count = rejected
        import_run.status = ImportRun.Status.PARTIAL if rejected else ImportRun.Status.COMPLETED
        import_run.save(update_fields=["received_count", "created_count", "updated_count", "rejected_count", "status"])
        source.last_successful_import_at = import_run.created_at
        source.save(update_fields=["last_successful_import_at"])
        AuditEvent.objects.create(
            actor_id_snapshot=actor_id,
            action="catalog.import.completed",
            target=f"source:{source.pk}:run:{import_run.pk}",
        )
        return IngestionResult(import_run.pk, received, created, updated, rejected)
