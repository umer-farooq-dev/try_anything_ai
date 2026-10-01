from decimal import Decimal

import pytest

from apps.catalog import selectors as catalog_selectors
from apps.catalog.models import Offer, Product
from apps.core.models import AuditEvent
from apps.ingestion import services
from apps.ingestion.models import ImportRun, ImportSnapshot
from apps.ingestion.tests.test_runs import _feed, _item

pytestmark = pytest.mark.django_db
GOOD = _feed(_item("RB3025-001"), _item("RB3025-002", color="Black"))


def test_P3_T16_rollback_after_a_bad_run_restores_the_last_good_state(source, feed):
    feed["body"] = GOOD
    good = services.run_source(source=source)
    assert good is not None and good.status == "SUCCEEDED"
    snapshot = ImportSnapshot.objects.get()
    assert len(snapshot.state["offers"]) == 2 and set(snapshot.state["products"].values()) == {"PUBLISHED"}

    feed["body"] = _feed(_item("RB3025-001", price="1.00 EUR"), _item("RB3025-002", color="Black"),
                         _item("RB9000", group="RB9000", title="Mystery"))  # fmt: skip
    services.run_source(source=source)  # the bad run: a 1 € price and an unknown product
    assert Offer.objects.get(variant__source_variant_id="RB3025-001").amount == Decimal("1.00")

    run = services.rollback_to_snapshot(source=source, snapshot=snapshot, actor=None)
    after = catalog_selectors.source_state(source=source)
    assert {key: after["products"][key] for key in snapshot.state["products"]} == snapshot.state["products"]
    assert {key: after["offers"][key] for key in snapshot.state["offers"]} == snapshot.state["offers"]
    assert Product.objects.get(title="Mystery").status == "REVIEW"  # appeared after the snapshot: held for review
    assert Offer.objects.get(variant__source_variant_id="RB9000").is_stale
    assert (run.kind, run.status) == ("ROLLBACK", "SUCCEEDED")
    source.refresh_from_db()
    assert (source.status, source.paused_reason) == ("PAUSED", "rolled back")
    audit = AuditEvent.objects.get(action="source.rolled_back").after or {}
    assert audit["snapshot_run"] == good.public_id and audit["rollback_run"] == run.public_id


def test_P3_T16_only_the_latest_ten_snapshots_are_kept(source, feed):
    for number in range(12):
        feed["body"] = _feed(_item("RB3025-001", price=f"{100 + number}.00 EUR"))
        services.run_source(source=source)
    assert ImportRun.objects.filter(status="SUCCEEDED").count() == 12
    assert ImportSnapshot.objects.count() == 10
