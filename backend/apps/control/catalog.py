"""Control console → Catalog (P3-T01): brands, categories, products; System settings → Site settings.

Writes go through catalog.services (audited); product status only moves through the docs/06 state machine.
Labels and errors are translation keys.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.assets import selectors as assets_selectors
from apps.catalog import selectors as catalog
from apps.catalog import services as catalog_services
from apps.catalog.enums import (
    BrandStatus,
    BrandTier,
    CategoryKind,
    DuplicateStatus,
    GarmentType,
    Gender,
    ImageClass,
    MediaView,
    ProductStatus,
    TryOnMode,
)
from apps.core import storage
from apps.core.exceptions import DomainError
from apps.ingestion import services as ingestion_services
from apps.localization import selectors as l10n
from apps.localization import services as l10n_services
from apps.subscriptions import selectors as subscriptions

from .access import reauth_required, reauth_response, staff_required
from .forms import BrandForm, CategoryForm, HomepageForm, ProductForm, SiteSettingsForm


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code, **params))


def _error_key(error: DomainError) -> str:
    if error.code == "INVALID_STATE_TRANSITION":
        return "control.catalog.error.invalid_transition"
    codes = [code for values in error.fields.values() for code in values]
    return f"control.catalog.error.{codes[0]}" if codes else "control.catalog.error.invalid"


# --- Translation tab (ADR-026) on brand, category and product pages

TRANSLATED = {  # owner type → (lookup by public id, change permission, page to return to, fields)
    "brand": (catalog.brand, "catalog.change_brand", "control:catalog_brand_edit", ("name", "description")),
    "category": (catalog.category, "catalog.change_category", "control:catalog_category_edit", ("name",)),
    "product": (catalog.console_product, "catalog.change_product", "control:catalog_product", ("title", "description")),
    "plan": (
        subscriptions.console_plan,
        "subscriptions.change_plan",
        "control:plan_detail",
        ("name", "tagline", "bullets"),
    ),
}


def _translation_tab(request, owner_type: str, owner) -> dict:
    default_language = l10n.defaults()[0]
    languages = [lang for lang in l10n.console_languages() if lang.code != default_language]
    code = request.GET.get("lang", "")
    language = next((lang for lang in languages if lang.code == code), languages[0] if languages else None)
    return {
        "owner_type": owner_type,
        "owner": owner,
        "languages": languages,
        "language": language,
        "fields": TRANSLATED[owner_type][3],
        "row": l10n.translation_row(owner_type, owner, language) if language else None,
        "can_translate": request.user.has_perm(TRANSLATED[owner_type][1]),
    }


@staff_required("catalog.view_product")
@require_POST
def translation_save(request, owner_type, public_id):
    if owner_type not in TRANSLATED:
        raise Http404
    find, permission, page, fields = TRANSLATED[owner_type]
    if not request.user.has_perm(permission):
        raise PermissionDenied
    owner = find(public_id)
    language = next((lang for lang in l10n.console_languages() if lang.code == request.POST.get("lang")), None)
    if owner is None or language is None:
        raise Http404
    l10n_services.save_manual_translation(
        owner_type=owner_type, owner=owner, language=language, actor=request.user,
        values={name: request.POST.get(name, "") for name in fields}, publish=request.POST.get("publish") == "1",
    )  # fmt: skip
    _say(request, messages.SUCCESS, "control.catalog.saved")
    response = redirect(page, public_id=public_id)
    response["Location"] += f"?lang={language.code}"
    return response


# --- Brands


@staff_required("catalog.view_brand")
def brands(request):
    search, status = request.GET.get("q", ""), request.GET.get("status", "")
    page = Paginator(catalog.console_brands(search, status), 50).get_page(request.GET.get("page"))
    context = {"brands": page, "search": search, "status": status, "statuses": BrandStatus.values}
    return render(request, "control/pages/catalog/brands.html", context)


def _brand_form(request, form, brand=None, error=None):
    context = {
        "form": form,
        "brand": brand,
        "live_products": catalog.brand_live_product_count(brand) if brand else 0,
        "brand_categories": catalog.console_brand_categories(brand) if brand else [],
        "can_edit": request.user.has_perm("catalog.change_brand"),
        "translation": _translation_tab(request, "brand", brand) if brand else None,
        "error": error,
        "tiers": BrandTier.values,
        "statuses": catalog_services.STAFF_BRAND_STATUSES,
    }
    return render(request, "control/pages/catalog/brand_form.html", context)


def _save_brand(request, brand=None):
    form = BrandForm(request.POST)
    if not form.is_valid():
        return _brand_form(request, form, brand, "control.catalog.error.invalid")
    try:
        saved = catalog_services.save_brand(**form.cleaned_data, brand=brand, actor=request.user, request=request)
    except DomainError as error:
        return _brand_form(request, form, brand, _error_key(error))
    _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:catalog_brand_edit", public_id=saved.public_id)


@staff_required("catalog.add_brand")
def brand_new(request):
    if request.method == "POST":
        return _save_brand(request)
    return _brand_form(request, BrandForm(initial={"tier": BrandTier.HIGH_STREET, "status": BrandStatus.DRAFT}))


@staff_required("catalog.view_brand")
def brand_edit(request, public_id):
    brand = get_object_or_404(catalog.console_brands(), public_id=public_id)
    if request.method == "POST":
        if not request.user.has_perm("catalog.change_brand"):
            raise PermissionDenied
        return _save_brand(request, brand)
    initial = {
        "name": brand.name,
        "slug": brand.slug,
        "country": brand.country,
        "tier": brand.tier,
        "status": brand.status,
        "is_featured": brand.is_featured,
        "featured_rank": brand.featured_rank,
        "description": brand.description,
    }
    return _brand_form(request, BrandForm(initial=initial), brand)


@staff_required("catalog.change_brand")
@require_POST
def brand_category(request, public_id):
    """Show/hide a category on the brand's public page and set its order."""
    brand = get_object_or_404(catalog.console_brands(), public_id=public_id)
    category = catalog.category(request.POST.get("category", ""))
    order = request.POST.get("sort_order", "0").strip() or "0"
    if category is None or not order.lstrip("-").isdigit():
        _say(request, messages.ERROR, "control.catalog.error.invalid")
    else:
        catalog_services.save_brand_category(
            brand=brand, category=category, is_visible=request.POST.get("is_visible") == "on",
            sort_order=max(-32768, min(32767, int(order))), actor=request.user, request=request,
        )  # fmt: skip
        _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:catalog_brand_edit", public_id=brand.public_id)


@staff_required("catalog.change_product")
@require_POST
def brand_archive(request, public_id):
    """A brand issue: every product of the brand archived at once, its active sources paused."""
    brand = get_object_or_404(catalog.console_brands(), public_id=public_id)
    try:
        count = ingestion_services.archive_brand(
            brand=brand, reason=request.POST.get("reason", ""), actor=request.user, request=request
        )
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.catalog.brand_archived", count=count)
    return redirect("control:catalog_brand_edit", public_id=brand.public_id)


@staff_required("ingestion.takedown_merchantsource")
@require_POST
def brand_takedown(request, public_id):
    """docs/07 F10 for a whole brand (Partner Manager / Super Admin + re-auth). Final."""
    brand = get_object_or_404(catalog.console_brands(), public_id=public_id)
    if response := reauth_response(request):
        return response
    try:
        count = ingestion_services.take_down_brand(
            brand=brand, reason=request.POST.get("reason", ""), evidence=request.POST.get("evidence", ""),
            actor=request.user, request=request,
        )  # fmt: skip
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.catalog.brand_taken_down", count=count)
    return redirect("control:catalog_brand_edit", public_id=brand.public_id)


# --- Categories


@staff_required("catalog.view_category")
def categories(request):
    return render(request, "control/pages/catalog/categories.html", {"categories": catalog.console_categories()})


def _category_form(request, form, category=None, error=None):
    context = {
        "form": form,
        "category": category,
        "error": error,
        "parents": [row for row in catalog.console_categories() if not category or row.pk != category.pk],
        "kinds": CategoryKind.values,
        "garments": GarmentType.values,
        "modes": TryOnMode.values,
        "translation": _translation_tab(request, "category", category) if category else None,
    }
    return render(request, "control/pages/catalog/category_form.html", context)


def _save_category(request, category=None):
    form = CategoryForm(request.POST)
    if not form.is_valid():
        return _category_form(request, form, category, "control.catalog.error.invalid")
    data = dict(form.cleaned_data)
    parent_id = data.pop("parent")
    parent = catalog.category(parent_id)
    try:
        if parent_id and parent is None:
            raise DomainError("VALIDATION_ERROR", fields={"parent": ["invalid"]})
        saved = catalog_services.save_category(
            **data, parent=parent, category=category, actor=request.user, request=request
        )
    except DomainError as error:
        return _category_form(request, form, category, _error_key(error))
    _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:catalog_category_edit", public_id=saved.public_id)


@staff_required("catalog.add_category")
def category_new(request):
    if request.method == "POST":
        return _save_category(request)
    initial = {
        "parent": request.GET.get("parent", ""),
        "kind": CategoryKind.OTHER,
        "garment_type": GarmentType.NONE,
        "default_tryon_mode": TryOnMode.NONE,
        "sort_order": 0,
        "is_active": True,
    }
    return _category_form(request, CategoryForm(initial=initial))


@staff_required("catalog.change_category")
def category_edit(request, public_id):
    category = catalog.category(public_id)
    if category is None:
        raise Http404
    if request.method == "POST":
        return _save_category(request, category)
    initial = {
        "name": category.name,
        "slug": category.slug,
        "parent": category.parent.public_id if category.parent else "",
        "kind": category.kind,
        "garment_type": category.garment_type,
        "default_tryon_mode": category.default_tryon_mode,
        "sort_order": category.sort_order,
        "is_active": category.is_active,
    }
    return _category_form(request, CategoryForm(initial=initial), category)


# --- Products


@staff_required("catalog.view_product")
def products(request):
    search, status, brand = request.GET.get("q", ""), request.GET.get("status", ""), request.GET.get("brand", "")
    page = Paginator(catalog.console_products(search, status, brand), 50).get_page(request.GET.get("page"))
    context = {
        "products": page,
        "search": search,
        "status": status,
        "brand": brand,
        "statuses": ProductStatus.values,
        "brands": catalog.console_brands(),
    }
    return render(request, "control/pages/catalog/products.html", context)


@staff_required("catalog.view_product")
def product_detail(request, public_id):
    product = catalog.console_product(public_id)
    if product is None:
        raise Http404
    if request.method == "POST":
        if not request.user.has_perm("catalog.change_product"):
            raise PermissionDenied
        try:
            if request.POST.get("action") == "view":  # ADR-040 front/back of the garment
                media = get_object_or_404(product.media, public_id=request.POST.get("media", ""))
                catalog_services.set_media_view(media=media, view=request.POST.get("view", ""), actor=request.user,
                                                request=request)  # fmt: skip
            elif request.POST.get("action") == "image_class":
                media = get_object_or_404(product.media, public_id=request.POST.get("media", ""))
                catalog_services.set_image_class(
                    media=media, image_class=request.POST.get("image_class", ""), actor=request.user, request=request
                )
            elif request.POST.get("action") == "status":
                catalog_services.staff_transition_product(
                    product=product,
                    to=request.POST.get("to", ""),
                    reason=request.POST.get("reason", "")[:200],
                    actor=request.user,
                    request=request,
                )
            else:
                form = ProductForm(request.POST)
                category = catalog.category(form.data.get("category", "")) if form.is_valid() else None
                if category is None:
                    raise DomainError("VALIDATION_ERROR", fields={"category": ["invalid"]})
                data = {name: value for name, value in form.cleaned_data.items() if name != "category"}
                catalog_services.save_product_details(
                    product=product, category=category, **data, actor=request.user, request=request
                )
        except DomainError as error:
            _say(request, messages.ERROR, _error_key(error))
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:catalog_product", public_id=product.public_id)
    context = {
        "product": product,
        "categories": catalog.console_categories(),
        "genders": Gender.values,
        "image_classes": ImageClass.values,
        "media_views": MediaView.values,
        "next_statuses": catalog_services.STAFF_TRANSITIONS.get(product.status, []),
        "can_edit": request.user.has_perm("catalog.change_product"),
        "translation": _translation_tab(request, "product", product),
        "tryon_asset": assets_selectors.asset_for_product(product),
    }
    return render(request, "control/pages/catalog/product_detail.html", context)


# --- Duplicates (ADR-028)


@staff_required("catalog.view_product")
def duplicates(request):
    status = request.GET.get("status", "OPEN")
    page = Paginator(catalog.duplicate_candidates(status), 50).get_page(request.GET.get("page"))
    context = {"rows": page, "status": status, "statuses": DuplicateStatus.values,
               "can_edit": request.user.has_perm("catalog.change_product")}  # fmt: skip
    return render(request, "control/pages/catalog/duplicates.html", context)


@staff_required("catalog.change_product")
@require_POST
def duplicate_action(request, pk):
    candidate = catalog.duplicate_candidate(pk)
    if candidate is None:
        raise Http404
    action = request.POST.get("action", "")
    try:
        if action == "dismiss":
            catalog_services.dismiss_duplicate(candidate=candidate, actor=request.user, request=request)
        else:
            catalog_services.merge_duplicate(
                candidate=candidate, actor=request.user, keep_duplicate=action == "keep_duplicate", request=request
            )
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:catalog_duplicates")


# --- Catalog → Home page (P4-T09): sections, hero product, up to 3 banners (homepage_config)


@staff_required("catalog.change_homepage")
def homepage(request):
    config, error = catalog.homepage_config(), None
    if request.method == "POST":
        form = HomepageForm(request.POST)
        banners = [
            {key: request.POST.get(f"banner_{index}_{key}", "") for key in catalog_services.BANNER_FIELDS}
            for index in range(catalog_services.MAX_BANNERS)
        ]
        video_slots = catalog_services.HOME_VIDEO_SLOTS
        try:
            if not form.is_valid():
                raise DomainError("VALIDATION_ERROR")
            catalog_services.save_homepage_config(
                **form.cleaned_data, banners=banners, actor=request.user, request=request,
                videos={slot: request.FILES.get(f"video_{slot}") for slot in video_slots},
                remove_videos=tuple(slot for slot in video_slots if request.POST.get(f"remove_video_{slot}")),
            )  # fmt: skip
        except DomainError as exc:
            error = _error_key(exc)
            config = config | {"banners": banners}
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
            return redirect("control:homepage")
    slots = config["banners"] + [{}] * (catalog_services.MAX_BANNERS - len(config["banners"]))
    saved = catalog.homepage_config()
    keys = [saved["hero_video_key"], *(saved["step_video_keys"] + ["", "", ""])[:3]]
    videos = [{"slot": slot, "label": f"control.homepage.video_{slot}", "url": storage.public_url(key) if key else ""}
              for slot, key in zip(catalog_services.HOME_VIDEO_SLOTS, keys, strict=True)]  # fmt: skip
    return render(request, "control/pages/catalog/homepage.html",
                  {"config": config, "slots": slots, "error": error, "videos": videos,
                   "video_max_mb": catalog_services.HOME_VIDEO_MAX_BYTES // (1024 * 1024)})  # fmt: skip


# --- System settings → Site settings (Super Admin + re-auth)


@staff_required("catalog.change_sitesetting")
@reauth_required
def site_settings(request):
    error = None
    if request.method == "POST":
        form = SiteSettingsForm(request.POST)
        try:
            if not form.is_valid():
                raise DomainError("VALIDATION_ERROR")
            catalog_services.save_site_settings(**form.cleaned_data, actor=request.user, request=request)
        except DomainError as exc:
            error = _error_key(exc)
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
            return redirect("control:site_settings")
    context = {
        "settings": catalog.site_settings(),
        "currencies": [c for c in l10n.console_currencies() if c.enabled],
        "error": error,
    }
    return render(request, "control/pages/catalog/site_settings.html", context)
