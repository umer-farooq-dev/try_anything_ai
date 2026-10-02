"""Phase 3 exit gate: 40 pilot products import idempotently, totals reconcile, last-good rollback works."""

from decimal import Decimal

import pytest

from apps.catalog import selectors as catalog_selectors
from apps.catalog.models import Offer, Product, ProductMedia, Variant
from apps.core.models import AuditEvent
from apps.ingestion import services
from apps.ingestion.models import DeadLetterRecord, ImportSnapshot, SourceProductRecord
from apps.ingestion.tests.test_runs import _feed, _item

pytestmark = pytest.mark.django_db
PILOT = 40


def _pilot(price_of=lambda number: f"{100 + number}.00 EUR") -> bytes:
    return _feed(*(
        _item(f"P{number:03}", group=f"G{number:03}", title=f"Pilot Frame {number}", price=price_of(number))
        for number in range(PILOT)
    ))  # fmt: skip


def _tables() -> tuple[int, ...]:
    return tuple(model.objects.count() for model in (Product, Variant, Offer, ProductMedia, SourceProductRecord))


def test_phase3_exit_gate_pilot_import_is_idempotent_reconciles_and_rolls_back(source, feed):
    feed["body"] = _pilot()
    first = services.run_source(source=source)
    assert first is not None and first.status == "SUCCEEDED"
    counts = first.counts
    # totals reconcile: every fetched item is accounted for, and the catalog holds exactly what was created
    assert (
        counts["fetched"]
        == PILOT
        == counts["created"] + counts["updated"] + counts["unchanged"] + counts["dead_lettered"]
    )
    assert (Product.objects.count(), Variant.objects.count(), Offer.objects.count()) == (PILOT, PILOT, PILOT)
    assert Product.objects.filter(status="PUBLISHED").count() == PILOT and not DeadLetterRecord.objects.exists()
    tables = _tables()

    second = services.run_source(source=source)  # the same feed again
    assert second is not None and (second.counts["created"], second.counts["unchanged"]) == (0, PILOT)
    assert _tables() == tables  # idempotent: no duplicate product, variant, offer, image or record

    good = ImportSnapshot.objects.filter(run=first).get()
    feed["body"] = _pilot(lambda number: "1.00 EUR" if number < 10 else f"{100 + number}.00 EUR")  # a bad feed
    services.run_source(source=source)
    assert Offer.objects.filter(amount=Decimal("1.00")).count() == 10

    services.rollback_to_snapshot(source=source, snapshot=good, actor=None)
    state = catalog_selectors.source_state(source=source)
    assert state == good.state  # statuses and offers exactly as after the good run
    assert not Offer.objects.filter(held=True).exists()  # the 1 € price spikes are no longer held
    assert AuditEvent.objects.filter(action="source.rolled_back").exists()
