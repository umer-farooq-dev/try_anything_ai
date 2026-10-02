from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps
from django.core.cache import cache
from django.utils import timezone

from apps.catalog import services
from apps.catalog.models import BrandCategory, Offer, Product, ProductMedia, Variant
from apps.localization.models import Currency

pytestmark = pytest.mark.django_db
API = "/api/v1"


def _brand(name, **extra):
    fields: dict[str, Any] = {"slug": "", "country": "", "tier": "PREMIUM", "status": "ACTIVE", "is_featured": False,
              "featured_rank": None, "description": ""} | extra  # fmt: skip
    return services.save_brand(name=name, **fields)


def _category(name, parent=None, **extra):
    fields: dict[str, Any] = {"slug": "", "kind": "GLASSES", "garment_type": "NONE", "default_tryon_mode": "LIVE_3D",
              "sort_order": 0, "is_active": True} | extra  # fmt: skip
    return services.save_category(name=name, parent=parent, **fields)


@pytest.fixture
def catalog():
    cache.clear()  # throttle counters and cached locale lookups
    Currency.objects.get_or_create(code="EUR", defaults={"name": "Euro", "symbol": "€"})
    rayban, oakley = _brand("Ray-Ban", is_featured=True, featured_rank=1), _brand("Oakley", tier="LUXURY")
    eyewear = _category("Eyewear")
    sunglasses = _category("Sunglasses", parent=eyewear)
    frames = _category("Frames", parent=eyewear)
    sources = apps.get_model("ingestion", "MerchantSource").objects  # catalog never imports ingestion
    source = sources.create(brand=rayban, name="RB", type="BRAND_API", base_url="https://x.test")
    now = timezone.now()

    def product(title, brand=rayban, category=sunglasses, *, price="100.00", currency="EUR", age_days=1,
                status="PUBLISHED", color="BLACK", size="M", in_stock=True, gender="UNISEX"):  # fmt: skip
        row = Product.objects.create(
            brand=brand, category=category, title=title, slug=services.product_slug(brand.slug, title, title[:6]),
            first_seen_at=now - timedelta(days=age_days), status=status, gender=gender,
        )  # fmt: skip
        variant = Variant.objects.create(product=row, source=source, source_variant_id=title, color_family=color,
                                         size_label=size, color_name=color.title())  # fmt: skip
        Offer.objects.create(variant=variant, source=source, amount=Decimal(price), currency=currency,
                             in_stock=in_stock, product_url=f"https://shop.ray-ban.example/{row.slug}",
                             checked_at=now)  # fmt: skip
        image = ProductMedia.objects.create(product=row, variant=variant, source_url="https://cdn.example/a.jpg",
                                            sha256=title.ljust(64, "x")[:64], width=1200, height=900,
                                            rights_status="APPROVED", role="PRIMARY")  # fmt: skip
        row.primary_media = image
        row.save()
        services.refresh_search(product_ids=[row.pk])
        return row

    return {
        "aviator": product("Aviator Classic", price="153.00", age_days=2),
        "wayfarer": product("Wayfarer", price="129.00", color="RED", age_days=1, gender="WOMEN"),
        "frame": product("Optical Frame RX", category=frames, price="99.00", in_stock=False, age_days=60),
        "holbrook": product("Holbrook", brand=oakley, price="180.00", currency="USD", age_days=3),
        "draft": product("Hidden Draft", status="REVIEW"),
        "rayban": rayban, "oakley": oakley, "eyewear": eyewear, "frames": frames, "sunglasses": sunglasses,
    }  # fmt: skip


def _titles(response):
    assert response.status_code == 200, response.content
    return [row["title"] for row in response.json()["results"]]


def test_P3_T10_product_list_filters_and_shape(client, catalog):
    body = client.get(f"{API}/products").json()
    assert [row["title"] for row in body["results"]] == ["Wayfarer", "Aviator Classic", "Holbrook", "Optical Frame RX"]
    first = body["results"][0]
    assert first["price"] == {"amount": "129.00", "currency": "EUR"} and first["compare_at"] is None
    assert first["brand"]["slug"] == "ray-ban" and first["category"]["path"] == "eyewear/sunglasses"
    assert first["image"]["url"] == "https://cdn.example/a.jpg" and first["image"]["width"] == 1200
    assert (first["is_new"], first["colors"], first["tryon"]) == (True, ["RED"], {"mode": "NONE", "beta": False})
    assert body["has_more"] is False

    assert _titles(client.get(f"{API}/products?brand=oakley")) == ["Holbrook"]
    assert _titles(client.get(f"{API}/products?category=eyewear/frames")) == ["Optical Frame RX"]
    assert len(_titles(client.get(f"{API}/products?category=eyewear"))) == 4  # sub-categories included
    assert _titles(client.get(f"{API}/products?color=RED&color=WHITE")) == ["Wayfarer"]
    assert _titles(client.get(f"{API}/products?gender=WOMEN")) == ["Wayfarer"]
    assert "Optical Frame RX" not in _titles(client.get(f"{API}/products?in_stock=true"))
    assert _titles(client.get(f"{API}/products?price_min=140&price_max=160&currency=EUR")) == ["Aviator Classic"]
    assert _titles(client.get(f"{API}/products?price_min=100&currency=USD")) == ["Holbrook"]
    assert _titles(client.get(f"{API}/products?sort=price_asc&brand=ray-ban")) == [
        "Optical Frame RX", "Wayfarer", "Aviator Classic",
    ]  # fmt: skip
    assert _titles(client.get(f"{API}/products?new_arrivals=true&brand=ray-ban")) == ["Wayfarer", "Aviator Classic"]

    bad = client.get(f"{API}/products?color=PLAID")
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "VALIDATION_ERROR"


def test_P3_T10_product_list_is_paginated_cached_and_cheap(client, catalog, django_assert_max_num_queries):
    client.get(f"{API}/products?limit=1")  # warms cached locale lookups and the settings row, as on a running site
    with django_assert_max_num_queries(6):
        response = client.get(f"{API}/products?limit=2")
    body = response.json()
    assert len(body["results"]) == 2 and body["has_more"] is True
    rest = client.get(f"{API}/products?limit=2&cursor={body['next_cursor']}").json()
    assert [row["title"] for row in rest["results"]] == ["Holbrook", "Optical Frame RX"]

    assert response["Cache-Control"] == "public, max-age=60, stale-while-revalidate=300"
    assert client.get(f"{API}/products?limit=2", headers={"if-none-match": response["ETag"]}).status_code == 304


def test_P3_T10_brand_new_arrivals_only_recent_published_newest_first(client, catalog):
    assert _titles(client.get(f"{API}/brands/ray-ban/new-arrivals")) == ["Wayfarer", "Aviator Classic"]
    assert client.get(f"{API}/brands/unknown/new-arrivals").status_code == 404


def test_P3_T10_search_ranks_typos_and_follows_renames(client, catalog):
    assert _titles(client.get(f"{API}/products?q=aviator")) == ["Aviator Classic"]
    assert _titles(client.get(f"{API}/products?q=aviater")) == ["Aviator Classic"]  # trigram fallback
    assert _titles(client.get(f"{API}/products?q=oakley")) == ["Holbrook"]  # brand name is searchable
    services.save_brand(name="Oakley Sport", slug="oakley", country="", tier="LUXURY", status="ACTIVE",
                        is_featured=False, featured_rank=None, description="", brand=catalog["oakley"])  # fmt: skip
    assert _titles(client.get(f"{API}/products?q=sport")) == ["Holbrook"]

    suggest = client.get(f"{API}/search/suggest?q=Ray").json()
    assert [brand["slug"] for brand in suggest["brands"]] == ["ray-ban"]
    assert {row["title"] for row in suggest["products"]} == {"Aviator Classic", "Wayfarer", "Optical Frame RX"}
    assert client.get(f"{API}/search/suggest?q=R").status_code == 400


def test_P3_T10_product_detail(client, catalog):
    aviator = catalog["aviator"]
    body = client.get(f"{API}/products/{aviator.slug}").json()
    assert body["title"] == "Aviator Classic" and body["price"] == {"amount": "153.00", "currency": "EUR"}
    variant = body["variants"][0]
    assert (variant["color_family"], variant["size_label"], variant["in_stock"]) == ("BLACK", "M", True)
    assert variant["media_ids"] == [body["media"][0]["id"]]
    assert body["buy"]["merchant_domain"] == "shop.ray-ban.example"
    assert body["buy"]["redirect_url"].startswith("http://testserver/r/")  # signed Buy link (P4-T05)
    assert body["tryon"]["requires_consent"] == [] and body["offers_checked_at"]
    assert "checked" in body["price_notice"]
    assert client.get(f"{API}/products/{catalog['draft'].slug}").status_code == 404  # not published
    assert client.get(f"{API}/products/nothing-here").json()["error"]["code"] == "NOT_FOUND"


def test_P3_T10_brands_categories_and_home(client, catalog):
    assert [b["slug"] for b in client.get(f"{API}/brands").json()["results"]] == ["oakley", "ray-ban"]
    assert [b["slug"] for b in client.get(f"{API}/brands?letter=r").json()["results"]] == ["ray-ban"]
    assert [b["slug"] for b in client.get(f"{API}/brands?tier=LUXURY").json()["results"]] == ["oakley"]

    brand = client.get(f"{API}/brands/ray-ban").json()
    assert [(c["path"], c["count"]) for c in brand["categories"]] == [("eyewear/frames", 1), ("eyewear/sunglasses", 2)]
    BrandCategory.objects.create(brand=catalog["rayban"], category=catalog["frames"], is_visible=False)
    assert [c["path"] for c in client.get(f"{API}/brands/ray-ban").json()["categories"]] == ["eyewear/sunglasses"]

    tree = client.get(f"{API}/categories").json()
    assert [(n["path"], [c["path"] for c in n["children"]]) for n in tree] == [
        ("eyewear", ["eyewear/frames", "eyewear/sunglasses"]),
    ]  # fmt: skip

    home = client.get(f"{API}/home").json()
    assert [b["slug"] for b in home["featured_brands"]] == ["ray-ban"]
    assert [p["title"] for p in home["new_arrivals"]] == ["Wayfarer", "Aviator Classic", "Holbrook"]
    assert [c["path"] for c in home["categories"]] == ["eyewear"] and home["banners"] == []
