"""P10 acceptance (phase-10.md): favorites and looks with plan limits, guest → user merge, style profile,
explainable recommendations that respect privacy choices and stock, and a funnel that reconciles."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from waffle.models import Switch

from apps.accounts import services as accounts
from apps.accounts.enums import ConsentPurpose
from apps.accounts.models import ConsentPolicy, GuestSession
from apps.affiliate.models import AffiliateClick
from apps.analytics import selectors as analytics_selectors
from apps.analytics import services as analytics
from apps.analytics.models import DailyFunnel
from apps.catalog import services as catalog_services
from apps.catalog.models import DuplicateCandidate, Offer, Product, Variant
from apps.catalog.tests.test_public_api import API, catalog  # noqa: F401 - fixture
from apps.engagement import services
from apps.engagement.models import Favorite, SavedLook
from apps.subscriptions import selectors as plan_selectors
from apps.subscriptions.models import PlanEntitlement

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
JSON = "application/json"


@pytest.fixture
def guest(client):
    client.post(f"{API}/guest/session", {}, content_type=JSON)
    return client


@pytest.fixture
def user(client):
    row = User.objects.create_user("ada@example.com", password=PASSWORD)
    client.force_login(row)
    return row


@pytest.fixture
def recs_on():
    Switch.objects.update_or_create(name=services.SWITCH, defaults={"active": True})


def _limit(audience: str, feature: str, limit: int):
    PlanEntitlement.objects.filter(feature__key=feature, plan_version__plan__audience=audience).update(
        value={"limit": limit}
    )
    plan_selectors.invalidate_all()


def _favorite(client, product):
    return client.post(f"{API}/favorites", {"product": product.public_id}, content_type=JSON)


def test_P10_T01_favorites_are_saved_once_listed_removed_and_private(client, guest, catalog):  # noqa: F811
    first = _favorite(guest, catalog["aviator"])
    assert first.status_code == 201 and first.json()["product"]["title"] == "Aviator Classic"
    assert _favorite(guest, catalog["aviator"]).status_code == 201 and Favorite.objects.count() == 1  # idempotent
    _favorite(guest, catalog["wayfarer"])
    listed = [row["product"]["title"] for row in guest.get(f"{API}/favorites").json()]
    assert listed == ["Wayfarer", "Aviator Classic"]
    assert _favorite(guest, catalog["draft"]).json()["error"]["fields"] == {"product": ["not_found"]}

    other = client.__class__()
    other.post(f"{API}/guest/session", {}, content_type=JSON)
    assert other.get(f"{API}/favorites").json() == []  # guest B never sees guest A's favorites
    assert other.delete(f"{API}/favorites/{catalog['aviator'].public_id}").status_code == 204
    assert Favorite.objects.count() == 2  # B's delete touched nothing of A's

    assert guest.delete(f"{API}/favorites/{catalog['aviator'].public_id}").status_code == 204
    assert [row["product"]["title"] for row in guest.get(f"{API}/favorites").json()] == ["Wayfarer"]
    assert client.__class__().get(f"{API}/favorites").json()["error"]["code"] == "SUBJECT_REQUIRED"


def test_P10_T01_plan_limits_favorites_and_looks(guest, catalog):  # noqa: F811
    _limit("GUEST", "FAVORITES_MAX", 1)
    assert _favorite(guest, catalog["aviator"]).status_code == 201
    over = _favorite(guest, catalog["wayfarer"])
    assert over.status_code == 403 and over.json()["error"]["code"] == "GUEST_LIMIT_SIGNUP_REQUIRED"
    look = guest.post(f"{API}/looks", {"title": "Weekend", "items": [{"product": catalog["aviator"].public_id}]},
                      content_type=JSON)  # fmt: skip
    assert look.json()["error"]["code"] == "GUEST_LIMIT_SIGNUP_REQUIRED"  # guest plan: no saved looks


def test_P10_T01_looks_crud_with_item_limit_and_ownership(client, user, catalog):  # noqa: F811
    items = [{"product": catalog["aviator"].public_id}, {"product": catalog["holbrook"].public_id}]
    created = client.post(f"{API}/looks", {"title": "Weekend", "items": items}, content_type=JSON)
    assert created.status_code == 201, created.content
    look = created.json()
    assert [i["product"]["brand"]["slug"] for i in look["items"]] == ["ray-ban", "oakley"]  # multi-brand

    patched = client.patch(f"{API}/looks/{look['id']}", {"title": "Beach", "items": items[:1]}, content_type=JSON)
    assert patched.json()["title"] == "Beach" and len(patched.json()["items"]) == 1
    assert [row["id"] for row in client.get(f"{API}/looks").json()] == [look["id"]]

    services.settings_row().__class__.objects.filter(pk=1).update(look_max_items=2)
    too_many = items + [{"product": catalog["wayfarer"].public_id}]
    response = client.post(f"{API}/looks", {"title": "Big", "items": too_many}, content_type=JSON)
    assert response.json()["error"]["fields"] == {"items": ["too_many"]}

    stranger = client.__class__()
    stranger.force_login(User.objects.create_user("bob@example.com", password=PASSWORD))
    assert stranger.get(f"{API}/looks/{look['id']}").status_code == 404
    assert stranger.delete(f"{API}/looks/{look['id']}").status_code == 404
    assert client.delete(f"{API}/looks/{look['id']}").status_code == 204
    assert not SavedLook.objects.exists()


def test_P10_guest_favorites_and_product_merges_follow_the_rows(guest, catalog):  # noqa: F811
    _favorite(guest, catalog["aviator"])
    _favorite(guest, catalog["wayfarer"])
    user = User.objects.create_user("ada@example.com", password=PASSWORD)
    Favorite.objects.create(subject_type="USER", subject_id=user.pk, product=catalog["aviator"])
    accounts.merge_guest_into_user(user=user, guest=GuestSession.objects.get())
    assert sorted(Favorite.objects.filter(subject_type="USER").values_list("product__title", flat=True)) == [
        "Aviator Classic", "Wayfarer"]  # fmt: skip
    assert not Favorite.objects.filter(subject_type="GUEST").exists()

    # ADR-028: the merged product's favorites move to the kept one (a duplicate favorite is dropped).
    candidate = DuplicateCandidate.objects.create(
        primary_product=catalog["aviator"], duplicate_product=catalog["wayfarer"], reason="SAME_GTIN", score=90
    )
    catalog_services.merge_duplicate(candidate=candidate, actor=user)
    assert list(Favorite.objects.values_list("product__title", flat=True)) == ["Aviator Classic"]


def test_P10_T02_style_profile_save_reset_and_users_only(client, guest, catalog):  # noqa: F811
    assert guest.get(f"{API}/me/style-profile").json()["error"]["code"] == "NOT_AUTHENTICATED"
    client.force_login(User.objects.create_user("ada@example.com", password=PASSWORD))
    body = {"sizes": {"top": "M"}, "budget_min": "50", "budget_max": "150", "currency": "EUR",
            "colors": ["RED"], "occasions": ["PARTY"], "disliked_tags": ["Leather"],
            "personalization_enabled": False}  # fmt: skip
    saved = client.put(f"{API}/me/style-profile", body, content_type=JSON).json()
    assert saved["sizes"]["top"] == "M" and saved["disliked_tags"] == ["leather"]
    assert saved["personalization_enabled"] is False
    bad = client.put(f"{API}/me/style-profile", body | {"budget_min": "200"}, content_type=JSON)
    assert bad.json()["error"]["fields"] == {"budget_max": ["below_min"]}
    reset = client.post(f"{API}/me/style-profile/reset").json()
    assert (reset["colors"], reset["budget_max"], reset["personalization_enabled"]) == ([], None, False)


def _recs(client, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    response = client.get(f"{API}/recommendations?{query}")
    assert response.status_code == 200, response.content
    return response.json()


def test_P10_T03_every_recommendation_has_a_reason_and_skips_unsellable(user, client, catalog, recs_on):  # noqa: F811
    stale = catalog["holbrook"]
    Offer.objects.filter(variant__product=stale).update(is_stale=True)
    rows = _recs(client, context="home")
    titles = [row["product"]["title"] for row in rows]
    assert titles and "Optical Frame RX" not in titles  # out of stock
    assert "Holbrook" not in titles and "Hidden Draft" not in titles  # stale offer, not published
    assert all(row["reason_code"] and row["reason_text"] and row["reason_text"] != row["reason_code"] for row in rows)

    switch = Switch.objects.get(name=services.SWITCH)
    switch.active = False
    switch.save()
    cache.clear()  # waffle flushes its cache on commit, which a test transaction never reaches
    assert _recs(client, context="home") == []


def test_P10_personalization_off_ignores_behaviour_immediately(user, client, catalog, recs_on):  # noqa: F811
    Favorite.objects.create(subject_type="USER", subject_id=user.pk, product=catalog["wayfarer"])  # RED
    red = catalog["aviator"]
    Variant.objects.filter(product=red).update(color_family="RED")
    assert [r["reason_code"] for r in _recs(client, context="home")
            if r["product"]["title"] == "Aviator Classic"] == ["SAVED_SIMILAR_COLOR"]  # fmt: skip

    services.save_style_profile(user_id=user.pk, data={"personalization_enabled": False}, currencies=["EUR"])
    personal_off = _recs(client, context="home")
    assert all(r["reason_code"] != "SAVED_SIMILAR_COLOR" for r in personal_off)
    assert "Wayfarer" in [r["product"]["title"] for r in personal_off]  # a saved product may come back too
    anonymous = client.__class__()
    anonymous.post(f"{API}/guest/session", {}, content_type=JSON)
    assert [r["product"]["id"] for r in personal_off] == [r["product"]["id"] for r in _recs(anonymous, context="home")]


def test_P10_T04_editorial_look_completes_the_pdp_look(client, guest, catalog, staff_user, recs_on):  # noqa: F811
    case = Product.objects.get(pk=catalog["frame"].pk)
    Offer.objects.filter(variant__product=case).update(in_stock=True)
    services.save_editorial_look(look=None, title="City", actor=staff_user,
                                 product_ids=[catalog["aviator"].public_id, case.public_id])  # fmt: skip
    rows = _recs(guest, context="pdp", product=catalog["aviator"].public_id)
    by_title = {r["product"]["title"]: r["reason_code"] for r in rows}
    assert by_title["Optical Frame RX"] == "COMPLETES_LOOK" and "Aviator Classic" not in by_title
    assert guest.get(f"{API}/looks").json() == []  # editorial looks are nobody's saved looks


@pytest.fixture
def staff_user():
    return User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)


def _events(client, product, event_id):
    batch = {"events": [{"event_id": event_id, "name": "PDP_VIEW", "occurred_at": timezone.now().isoformat(),
                         "product": product.public_id}]}  # fmt: skip
    return client.post(f"{API}/events/batch", batch, content_type=JSON)


def test_P10_T05_funnel_dedupes_events_and_reconciles_with_clicks(guest, catalog):  # noqa: F811
    ConsentPolicy.objects.create(purpose=ConsentPurpose.ANALYTICS, version="2026-10")
    guest.post(f"{API}/me/consents", {"purpose": "ANALYTICS", "granted": True, "policy_version": "2026-10"},
               content_type=JSON)  # fmt: skip
    event_id = str(uuid.uuid4())
    assert _events(guest, catalog["aviator"], event_id).json() == {"accepted": 1}
    assert _events(guest, catalog["aviator"], event_id).json() == {"accepted": 0}  # resent batch
    for index, product in enumerate([catalog["aviator"], catalog["aviator"], catalog["holbrook"]]):
        AffiliateClick.objects.create(offer=Offer.objects.get(variant__product=product), token_id=f"t{index}",
                                      destination_domain="shop.example")  # fmt: skip
    old = AffiliateClick.objects.create(offer=Offer.objects.get(variant__product=catalog["wayfarer"]),
                                        token_id="old", destination_domain="shop.example")  # fmt: skip
    AffiliateClick.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))

    today = timezone.now().date()
    analytics.build_funnel(today)
    analytics.build_funnel(today)  # rebuilding the day replaces it
    rows = {row.product.title: row for row in DailyFunnel.objects.select_related("product")}
    assert (rows["Aviator Classic"].views, rows["Aviator Classic"].outbound_clicks) == (1, 2)
    total = analytics_selectors.funnel_total(today, today)
    clicks_today = AffiliateClick.objects.filter(created_at__date=today).count()
    assert total["outbound_clicks"] == clicks_today == 3  # reconciles ±0 with AffiliateClick
    brands = {row["brand__slug"]: row for row in analytics_selectors.funnel_by_brand(today, today)}
    assert (brands["ray-ban"]["outbound_clicks"], brands["oakley"]["outbound_clicks"]) == (2, 1)
    assert analytics_selectors.popularity([catalog["aviator"].pk], since=timezone.now() - timedelta(days=1)) == {
        catalog["aviator"].pk: 1}  # fmt: skip


def test_P10_console_recommendation_settings_validate_and_switch(staff_user):
    data = {name: "0.2" for name in services.WEIGHTS} | {"rail_size": 6, "candidate_pool": 100,
                                                          "popularity_days": 14, "look_max_items": 8,
                                                          "neutral_colors": ["BLACK"]}  # fmt: skip
    row = services.save_settings(data=data, enabled=True, actor=staff_user)
    assert (row.rail_size, row.weight_size, row.neutral_colors) == (6, Decimal("0.2"), ["BLACK"])
    assert Switch.objects.get(name=services.SWITCH).active is True
    with pytest.raises(Exception) as error:
        services.save_settings(data=data | {"weight_size": "1.5"}, enabled=True, actor=staff_user)
    assert error.value.fields == {"weight_size": ["out_of_range"]}  # type: ignore[attr-defined]


def test_P10_T06_website_save_button_rails_saved_page_and_style_form(client, guest, catalog, recs_on):  # noqa: F811
    _favorite(guest, catalog["aviator"])
    pdp = guest.get(f"/p/{catalog['aviator'].slug}/").content.decode()
    assert f'data-favorite="{catalog["aviator"].public_id}"' in pdp and 'aria-pressed="true"' in pdp
    assert "data-add-to-look" in pdp and "You may also like" in pdp and "card-reason" in pdp
    assert "Picked for you" in guest.get("/").content.decode()
    saved = guest.get("/saved/").content.decode()
    assert "Aviator Classic" in saved and 'data-remove="favorite"' in saved

    assert guest.get("/account/style/").status_code == 302  # sign-in first
    user = User.objects.create_user("ada@example.com", password=PASSWORD)
    client.force_login(user)
    response = client.post("/account/style/", {"size_top": "M", "colors": ["RED"], "currency": "EUR",
                                               "budget_max": "120", "personalization_enabled": "on"})  # fmt: skip
    assert response.status_code == 302
    profile = services.style_profile(user.pk)
    assert (profile.sizes, profile.colors, profile.budget_max) == ({"top": "M"}, ["RED"], Decimal("120"))
    assert "Style profile" in client.get("/account/style/").content.decode()


def test_P10_console_pages(client, catalog, staff_login):  # noqa: F811
    admin = User.objects.create_superuser("root@example.com", password=PASSWORD)
    staff_login(client, admin)
    analytics.build_funnel(timezone.now().date())
    for url in ("/control/settings/recommendations/", "/control/catalog/looks/", "/control/reports/funnel/?days=7"):
        assert client.get(url).status_code == 200, url
    link = f"https://shop.example/p/{catalog['aviator'].slug}/"
    response = client.post(
        "/control/catalog/looks/", {"title": "City", "products": f"{link}\n{catalog['wayfarer'].slug}"}
    )
    look = SavedLook.objects.get(is_editorial=True)
    assert response["Location"] == f"/control/catalog/looks/{look.public_id}/"
    assert [i.product.title for i in look.items.all()] == ["Aviator Classic", "Wayfarer"]
    assert client.get(response["Location"]).status_code == 200
    client.post(f"/control/catalog/looks/{look.public_id}/delete/")
    assert not SavedLook.objects.exists()
    limits = {"rail_size": "4", "candidate_pool": "50", "popularity_days": "7", "look_max_items": "6"}
    form = {name: "0.3" for name in services.WEIGHTS} | limits | {"neutral_colors": ["BLACK", "WHITE"], "enabled": "on"}
    client.post("/control/settings/recommendations/", form)
    assert services.settings_row().rail_size == 4 and Switch.objects.get(name=services.SWITCH).active
