import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from src.catalog.models import (
    Brand,
    CatalogAlert,
    CatalogSnapshot,
    Category,
    DuplicateReview,
    ImportRun,
    MerchantSource,
    Offer,
    Product,
    SourceProductRecord,
    TaxonomyMapping,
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
    mapping = TaxonomyMapping.objects.filter(
        source=source, field=TaxonomyMapping.Field.CATEGORY, source_value=category_name, enabled=True,
    ).select_related("target_category").first()
    category, _ = (mapping.target_category, False) if mapping else Category.objects.get_or_create(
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
    previous_offer = Offer.objects.filter(source=source, external_offer_id=offer_external_id).first()
    offer, offer_created = Offer.objects.update_or_create(
        source=source,
        external_offer_id=offer_external_id,
        defaults={
            "variant": variant,
            "original_price": price,
            "currency": currency,
            "affiliate_url": affiliate_url,
            "in_stock": bool(offer_data.get("in_stock", True)),
            "valid_until": timezone.now() + timedelta(hours=source.freshness_hours),
        },
    )
    offer.full_clean()
    if previous_offer and previous_offer.original_price:
        percent_change = abs((price - previous_offer.original_price) / previous_offer.original_price * Decimal("100"))
        if percent_change >= source.price_change_alert_percent:
            CatalogAlert.objects.create(
                source=source,
                import_run=import_run,
                kind=CatalogAlert.Kind.PRICE_CHANGE,
                details={
                    "offer_id": previous_offer.pk,
                    "previous_price": str(previous_offer.original_price),
                    "new_price": str(price),
                    "currency": currency.code,
                    "percent_change": str(percent_change),
                },
            )
    record.product = product
    record.variant = variant
    record.review_status = SourceProductRecord.ReviewStatus.ACCEPTED
    record.save(update_fields=["product", "variant", "review_status"])
    duplicate = Product.objects.filter(brand=brand, name__iexact=product.name).exclude(pk=product.pk).first()
    if duplicate:
        DuplicateReview.objects.get_or_create(
            primary_product=duplicate,
            duplicate_product=product,
            defaults={"reason": "Matching brand and normalized product name from source import."},
        )
    return True, product_created or variant_created or offer_created


def _snapshot_source(source: MerchantSource, import_run: ImportRun) -> None:
    products = Product.objects.filter(primary_source=source).values("id", "brand_id", "category_id", "name", "description", "status", "quality_score")
    variants = Variant.objects.filter(source=source).values("id", "product_id", "name", "color", "size", "attributes", "status")
    offers = Offer.objects.filter(source=source).values(
        "id", "variant_id", "original_price", "currency_id", "affiliate_url", "in_stock", "valid_until",
    )
    CatalogSnapshot.objects.create(import_run=import_run, state={
        "products": [{**item, "quality_score": str(item["quality_score"])} for item in products],
        "variants": list(variants),
        "offers": [{
            **item,
            "original_price": str(item["original_price"]),
            "valid_until": item["valid_until"].isoformat() if item["valid_until"] else None,
        } for item in offers],
    })


def rollback_to_last_good_snapshot(source_id: int, *, actor_id: str = "") -> ImportRun:
    """Restore the preceding successful source snapshot without deleting audit history."""
    with transaction.atomic():
        source = MerchantSource.objects.select_for_update().get(pk=source_id)
        snapshots = CatalogSnapshot.objects.filter(
            import_run__source=source,
            import_run__status__in=[ImportRun.Status.COMPLETED, ImportRun.Status.PARTIAL],
        ).select_related("import_run").order_by("-created_at")
        if snapshots.count() < 2:
            raise ValidationError("A preceding successful snapshot is required for rollback.")
        snapshot = snapshots[1]
        state = snapshot.state
        product_ids = {item["id"] for item in state["products"]}
        variant_ids = {item["id"] for item in state["variants"]}
        offer_ids = {item["id"] for item in state["offers"]}
        Product.objects.filter(primary_source=source).exclude(pk__in=product_ids).update(status="archived")
        Variant.objects.filter(source=source).exclude(pk__in=variant_ids).update(status="archived")
        Offer.objects.filter(source=source).exclude(pk__in=offer_ids).update(in_stock=False, valid_until=timezone.now())
        for item in state["products"]:
            Product.objects.filter(pk=item["id"], primary_source=source).update(**{
                key: value for key, value in item.items() if key != "id"
            })
        for item in state["variants"]:
            Variant.objects.filter(pk=item["id"], source=source).update(**{
                key: value for key, value in item.items() if key != "id"
            })
        for item in state["offers"]:
            values = {key: value for key, value in item.items() if key != "id"}
            if values["valid_until"]:
                values["valid_until"] = datetime.fromisoformat(values["valid_until"])
            Offer.objects.filter(pk=item["id"], source=source).update(**values)
        rollback_run = ImportRun.objects.create(source=source, status=ImportRun.Status.ROLLED_BACK)
        AuditEvent.objects.create(
            actor_id_snapshot=actor_id,
            action="catalog.import.rolled_back",
            target=f"source:{source.pk}:snapshot:{snapshot.pk}:run:{rollback_run.pk}",
        )
        return rollback_run


def merge_duplicate_review(review_id: int, *, actor_id: str = "") -> DuplicateReview:
    with transaction.atomic():
        review = DuplicateReview.objects.select_for_update().select_related("primary_product", "duplicate_product").get(pk=review_id)
        if review.status != DuplicateReview.Status.OPEN:
            raise ValidationError("Only open duplicate reviews can be merged.")
        Variant.objects.filter(product=review.duplicate_product).update(product=review.primary_product)
        review.duplicate_product.status = "archived"
        review.duplicate_product.save(update_fields=["status"])
        review.status = DuplicateReview.Status.MERGED
        review.reviewed_at = timezone.now()
        review.save(update_fields=["status", "reviewed_at"])
        AuditEvent.objects.create(
            actor_id_snapshot=actor_id,
            action="catalog.duplicate.merged",
            target=f"review:{review.pk}:primary:{review.primary_product_id}:archived:{review.duplicate_product_id}",
        )
        return review


def ingest_normalized_records(source_id: int, records: Iterable[dict], *, actor_id: str = "") -> IngestionResult:
    """Ingest adapter-normalized data atomically; invalid rows become reviewable dead letters."""
    with transaction.atomic():
        source = MerchantSource.objects.select_for_update().get(pk=source_id)
        if not source.enabled:
            raise ValidationError("This merchant source is disabled.")
        import_run = ImportRun.objects.create(source=source, status=ImportRun.Status.RUNNING)
        offer_count_before = Offer.objects.filter(source=source, in_stock=True).count()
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
        offer_count_after = Offer.objects.filter(source=source, in_stock=True).count()
        if offer_count_before and offer_count_after < offer_count_before:
            drop_percent = Decimal(offer_count_before - offer_count_after) / Decimal(offer_count_before) * Decimal("100")
            if drop_percent >= source.catalog_drop_alert_percent:
                CatalogAlert.objects.create(
                    source=source,
                    import_run=import_run,
                    kind=CatalogAlert.Kind.CATALOG_DROP,
                    details={"before": offer_count_before, "after": offer_count_after, "percent_drop": str(drop_percent)},
                )
        _snapshot_source(source, import_run)
        source.last_successful_import_at = import_run.created_at
        source.save(update_fields=["last_successful_import_at"])
        AuditEvent.objects.create(
            actor_id_snapshot=actor_id,
            action="catalog.import.completed",
            target=f"source:{source.pk}:run:{import_run.pk}",
        )
        return IngestionResult(import_run.pk, received, created, updated, rejected)
