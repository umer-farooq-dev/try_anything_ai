"""P5-T01–T06 acceptance (phase-05.md): plans, decisions, atomic usage, immutable versions, preview, APIs."""

import threading
from datetime import timedelta

import pytest
import time_machine
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone

from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.subjects import Subject
from apps.subscriptions import selectors
from apps.subscriptions.enums import LedgerEntry, SubscriptionStatus, VersionStatus
from apps.subscriptions.models import Plan, PlanEntitlement, PlanPrice, Subscription, UsageCounter, UsageLedger
from apps.subscriptions.services import entitlements, plans, usage

pytestmark = pytest.mark.django_db
User = get_user_model()


def _user(email="u@example.com"):
    return User.objects.create_user(email, password="x" * 12)


def _plus_published(actor=None):
    plus = Plan.objects.get(code="plus")
    draft = plus.versions.get(status=VersionStatus.DRAFT)
    plans.mark_previewed(version=draft)
    return plans.publish_version(plan_version=draft, actor=actor)


def _subscribe(user, *, status=SubscriptionStatus.ACTIVE, period_end=None, ref="sub_1"):
    plus = Plan.objects.get(code="plus")
    if plus.current_version is None:
        _plus_published()
        plus.refresh_from_db()
    price = PlanPrice.objects.create(plan=plus, currency="USD", amount="9.99", provider="fake", provider_price_ref="p1")
    now = timezone.now()
    assert plus.current_version is not None
    return Subscription.objects.create(user=user, plan_version=plus.current_version, price=price, provider="fake",
                                       provider_subscription_ref=ref, status=status, current_period_start=now,
                                       current_period_end=period_end or now + timedelta(days=30),
                                       provider_updated_at=now)  # fmt: skip


def test_P5_T02_seeds_guest_free_and_a_paid_draft():
    guest = Plan.objects.get(code="guest")
    assert guest.current_version is not None
    entitlement = guest.current_version.entitlements.get(feature__key="TRYON_LIVE")
    assert (entitlement.value, entitlement.reset_period) == ({"limit": 3}, "ROLLING_24H")
    assert guest.current_version.entitlements.get(feature__key="TRYON_PHOTO").value == {"limit": 0}
    assert getattr(Plan.objects.get(code="free").current_version, "status", None) == VersionStatus.PUBLISHED
    assert Plan.objects.get(code="plus").current_version is None  # draft until the founder publishes it


def test_P5_T04_guest_at_limit_must_sign_up_and_release_twice_writes_one_entry():
    guest = Subject(SubjectType.GUEST, 1)
    held = [usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key=f"k{n}") for n in range(3)]
    with pytest.raises(DomainError) as error:
        usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key="k4")
    assert error.value.code == "GUEST_LIMIT_SIGNUP_REQUIRED"
    assert usage.release(reservation_id=held[0].reservation_id) is True
    assert usage.release(reservation_id=held[0].reservation_id) is False
    assert usage.commit(reservation_id=held[0].reservation_id) is False  # already closed
    assert (
        UsageLedger.objects.filter(reservation_id=held[0].reservation_id, entry_type=LedgerEntry.RELEASE).count() == 1
    )
    again = usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key="k5")  # the released slot is free
    retried = usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key="k5")  # same key: same hold
    assert retried.reservation_id == again.reservation_id
    assert entitlements.decide(subject=guest, feature="TRYON_LIVE").remaining == 0


def test_P5_T04_rolling_window_frees_slots_after_24_hours():
    guest = Subject(SubjectType.GUEST, 2)
    for n in range(3):
        usage.commit(
            reservation_id=usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key=f"r{n}").reservation_id
        )
    assert not entitlements.decide(subject=guest, feature="TRYON_LIVE").allowed
    with time_machine.travel(timezone.now() + timedelta(hours=24, minutes=1)):
        assert entitlements.decide(subject=guest, feature="TRYON_LIVE").remaining == 3


def test_P5_T04_stale_reservations_are_released():
    guest = Subject(SubjectType.GUEST, 3)
    usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key="s1")
    assert usage.release_stale(now=timezone.now() + timedelta(minutes=31)) == 1
    assert UsageCounter.objects.get().reserved == 0


def test_P5_T05_published_version_cannot_be_edited_and_subscribers_keep_their_version():
    user = _user()
    sub = _subscribe(user)
    v1 = sub.plan_version
    with pytest.raises(DomainError) as error:
        plans.save_entitlement(version=v1, feature="TRYON_PHOTO", raw={"limit": "99"}, reset_period="MONTHLY",
                               actor=None)  # fmt: skip
    assert error.value.code == "CONFLICT"
    draft = plans.new_draft(plan=v1.plan, actor=None)
    plans.save_entitlement(version=draft, feature="TRYON_PHOTO", raw={"limit": "99"}, reset_period="MONTHLY",
                           actor=None)  # fmt: skip
    with pytest.raises(DomainError):
        plans.publish_version(plan_version=draft, actor=None)  # preview required after the edit
    plans.mark_previewed(version=draft)
    plans.publish_version(plan_version=draft, actor=None)
    v1.refresh_from_db()
    assert v1.status == VersionStatus.SUPERSEDED
    subject = Subject(SubjectType.USER, user.pk)
    decision = entitlements.decide(subject=subject, feature="TRYON_PHOTO")
    assert decision.plan_version == v1 and decision.limit == 30  # still version 1 until the subscription changes


@pytest.mark.parametrize(
    ("status", "days_past_end", "paid"),
    [
        (SubscriptionStatus.TRIALING, -1, True),
        (SubscriptionStatus.ACTIVE, -1, True),
        (SubscriptionStatus.CANCEL_AT_PERIOD_END, -1, True),
        (SubscriptionStatus.PAST_DUE, 2, True),  # within the 3 grace days
        (SubscriptionStatus.PAST_DUE, 4, False),  # grace over
        (SubscriptionStatus.SUSPENDED, -1, False),
        (SubscriptionStatus.CANCELED, -1, False),
        (SubscriptionStatus.INCOMPLETE, -1, False),
    ],
)
def test_P5_T03_each_subscription_status_follows_the_access_policy(status, days_past_end, paid):
    user = _user()
    _subscribe(user, status=status, period_end=timezone.now() - timedelta(days=days_past_end))
    version = selectors.effective_plan_version(subject=Subject(SubjectType.USER, user.pk))
    assert version is not None and version.plan.code == ("plus" if paid else "free")


def test_P5_T05_preview_for_a_date_equals_the_actual_decision_on_that_date():
    user = _user()
    subject = Subject(SubjectType.USER, user.pk)
    future = timezone.now() + timedelta(days=10)
    preview = entitlements.summary(subject=subject, at=future)
    with time_machine.travel(future):
        actual = entitlements.summary(subject=subject)
    assert preview["plan_version"] == actual["plan_version"]
    assert {k: d.as_dict() for k, d in preview["features"].items()} == {
        k: d.as_dict() for k, d in actual["features"].items()
    }


def test_P5_T03_brand_access_rows_limit_a_version_to_listed_brands():
    from apps.catalog.tests.test_public_api import _brand

    allowed, other = _brand("Allowed Co"), _brand("Other Co")
    free = Plan.objects.get(code="free")
    draft = plans.new_draft(plan=free, actor=None)
    plans.set_brand_access(version=draft, brand=allowed, allowed=True, actor=None)
    plans.mark_previewed(version=draft)
    plans.publish_version(plan_version=draft, actor=None)
    subject = Subject(SubjectType.USER, _user().pk)
    assert entitlements.decide(subject=subject, feature="TRYON_LIVE", brand=allowed).allowed
    assert entitlements.decide(subject=subject, feature="TRYON_LIVE", brand=other).code == "ENTITLEMENT_DENIED"


def test_P5_T06_plans_and_entitlements_api(client):
    _plus_published()
    PlanPrice.objects.create(plan=Plan.objects.get(code="plus"), currency="USD", amount="9.99", provider="fake")
    body = client.get("/api/v1/plans").json()
    assert [p["code"] for p in body] == ["free", "plus"]
    plus = body[1]
    assert plus["prices"][0]["money"] == {"amount": "9.99", "currency": "USD"}
    assert {"key": "TRYON_LIVE", "value": {"unlimited": True}, "reset_period": "NONE"} in plus["features"]

    assert client.get("/api/v1/guest/entitlements").json()["error"]["code"] == "SUBJECT_REQUIRED"
    client.post("/api/v1/guest/session", {}, content_type="application/json")
    guest = client.get("/api/v1/guest/entitlements").json()
    assert guest["plan"]["audience"] == "GUEST" and guest["features"]["TRYON_LIVE"]["remaining"] == 3
    assert client.get("/api/v1/me/usage").status_code in (401, 403)


@pytest.mark.usefixtures("committed_db")
def test_P5_T04_twenty_concurrent_reserves_with_limit_three_succeed_exactly_three_times():
    guest = Subject(SubjectType.GUEST, 99)
    results: list[str] = []
    barrier = threading.Barrier(20)

    def attempt(n):
        barrier.wait()
        try:
            usage.reserve(subject=guest, feature="TRYON_LIVE", idempotency_key=f"c{n}")
            results.append("ok")
        except DomainError as error:
            results.append(error.code)
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt, args=(n,)) for n in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count("ok") == 3 and results.count("GUEST_LIMIT_SIGNUP_REQUIRED") == 17
    counter = UsageCounter.objects.get(subject_id=99)
    assert counter.reserved == 3 == UsageLedger.objects.filter(counter=counter, entry_type="RESERVE").count()


def test_P5_T01_one_active_guest_and_free_plan_only():
    with pytest.raises(DomainError):
        plans.save_plan(code="free2", name="Free 2", tagline="", bullets="", audience="FREE", is_public=True, rank=0,
                        trial_days=0, actor=None)  # fmt: skip
    assert PlanEntitlement.objects.filter(plan_version__plan__code="guest").count() == 6
