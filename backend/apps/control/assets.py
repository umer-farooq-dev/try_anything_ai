"""Control console → 3D assets (Phase 6): review queue with the 3D viewer, assets and versions, generation jobs,
bulk generation per brand/category, external GLB upload, colour variants, settings, kind rules, GPU service and
the model licence registry. Labels and errors are translation keys."""

import time

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.assets import selectors as assets
from apps.assets import services
from apps.assets.enums import CHECKLIST, Anchor, AssetStatus, JobStatus, ModelPurpose, Occluder, ScaleAxis
from apps.catalog import selectors as catalog
from apps.core.exceptions import DomainError
from apps.localization import selectors as l10n

from .access import reauth_required, staff_required


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code, **params))


def _error_key(error: DomainError) -> str:
    codes = [code for values in error.fields.values() for code in values]
    key = f"control.assets.error.{(codes[0] if codes else error.code).lower()}"
    return key if l10n.t(key, language=l10n.defaults()[0]) != key else "control.assets.error.invalid"


def _floats(raw: str, count: int = 3) -> list[float]:
    try:
        values = [float(v) for v in raw.replace(",", " ").split()]
    except ValueError:
        raise DomainError("VALIDATION_ERROR", fields={"calibration": ["invalid"]}) from None
    if len(values) != count:
        raise DomainError("VALIDATION_ERROR", fields={"calibration": ["invalid"]})
    return values


def _variant_rows(version, product) -> list[dict]:
    saved: dict[int, dict] = {row.variant_id: next(iter(row.overrides.values()), {}) for row in version.materials.all()}
    return [{"variant": variant, **saved.get(variant.pk, {})} for variant in product.variants.all()]


# --- Review queue and versions


@staff_required("assets.view_assetversion")
def review_queue(request):
    return render(request, "control/pages/assets/review.html", {"versions": assets.review_queue()})


@staff_required("assets.view_assetversion")
def version_detail(request, public_id):
    version = assets.version(public_id)
    if version is None:
        raise Http404
    product = version.asset.product
    context = {
        "version": version,
        "product": product,
        "photo": product.primary_media,
        "glb_url": assets.signed(version.glb_high_key) if version.glb_high_key else "",
        "sprite_url": assets.signed(version.sprite_key) if version.sprite_key else "",
        "thumbs": {view: assets.signed(key) for view, key in version.thumbnails.items()},
        "reviews": version.reviews.select_related("reviewer").order_by("-created_at"),
        "variant_rows": _variant_rows(version, product),
        "checklist": CHECKLIST,
        "opened_at": int(time.time()),
        "offset": " ".join(str(v) for v in version.calibration.get("offset_m", [0, 0, 0])),
        "rotation": " ".join(str(v) for v in version.calibration.get("rotation_deg", [0, 0, 0])),
    }
    return render(request, "control/pages/assets/version.html", context)


@staff_required("assets.review_assetversion")
@require_POST
def version_review(request, public_id):
    version = assets.version(public_id)
    if version is None:
        raise Http404
    opened = request.POST.get("opened_at", "")
    seconds = min(int(time.time()) - int(opened), 3600) if opened.isdigit() else None
    try:
        services.review(version=version, decision=request.POST.get("decision", ""),
                        checklist={item: item in request.POST for item in CHECKLIST},
                        notes=request.POST.get("notes", ""), reviewer=request.user, seconds=seconds,
                        request=request)  # fmt: skip
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
        return redirect("control:asset_version", public_id=version.public_id)
    _say(request, messages.SUCCESS, "control.assets.reviewed")
    return redirect("control:asset_review")


@staff_required("assets.publish_assetversion")
@require_POST
@reauth_required
def version_publish(request, public_id):
    version = assets.version(public_id)
    if version is None:
        raise Http404
    try:
        services.publish(version=version, actor=request.user, request=request)
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
    else:
        _say(request, messages.SUCCESS, "control.assets.published")
    return redirect("control:asset_detail", public_id=version.asset.public_id)


@staff_required("assets.review_assetversion")
@require_POST
def version_edit(request, public_id):
    """Calibration (offset/rotation) and colour-variant overrides on a draft or approved version."""
    version = assets.version(public_id)
    if version is None:
        raise Http404
    data = request.POST
    try:
        if data.get("action") == "calibration":
            services.save_calibration(version=version, offset_m=_floats(data.get("offset", "")),
                                      rotation_deg=_floats(data.get("rotation", "")), actor=request.user,
                                      request=request)  # fmt: skip
        elif data.get("action") == "material":
            variant = version.asset.product.variants.filter(public_id=data.get("variant", "")).first()
            if variant is None:
                raise Http404
            overrides = {data.get("material", "*") or "*": {"base_color": data.get("base_color", ""),
                                                            "metalness": data.get("metalness", ""),
                                                            "roughness": data.get("roughness", "")}}  # fmt: skip
            if data.get("clear"):
                overrides = {}
            services.save_material(version=version, variant=variant, overrides=overrides, actor=request.user,
                                   request=request)  # fmt: skip
        else:
            raise Http404
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
    else:
        _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:asset_version", public_id=version.public_id)


# --- Assets


@staff_required("assets.view_tryonasset")
def asset_list(request):
    status, search = request.GET.get("status", ""), request.GET.get("q", "")
    page = Paginator(assets.console_assets(status=status, search=search), 50).get_page(request.GET.get("page"))
    context = {"assets": page, "status": status, "search": search, "statuses": AssetStatus.values}
    return render(request, "control/pages/assets/list.html", context)


@staff_required("assets.view_tryonasset")
def asset_detail(request, public_id):
    asset = assets.asset(public_id)
    if asset is None:
        raise Http404
    context = {
        "asset": asset,
        "versions": asset.versions.order_by("-version"),
        "jobs": assets.jobs().filter(product=asset.product)[:20],
        "origins": ["ARTIST", "PARTNER_CAD", "MANUAL_UPLOAD"],
    }
    return render(request, "control/pages/assets/detail.html", context)


@staff_required("assets.publish_assetversion")
@require_POST
@reauth_required
def asset_rollback(request, public_id):
    asset = assets.asset(public_id)
    target = asset.versions.filter(public_id=request.POST.get("version", "")).first() if asset else None
    if asset is None or target is None:
        raise Http404
    try:
        if request.POST.get("action") == "unpublish":
            services.unpublish(asset=asset, actor=request.user, request=request)
        else:
            services.rollback(asset=asset, to_version=target, actor=request.user, request=request)
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
    else:
        _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:asset_detail", public_id=asset.public_id)


@staff_required("assets.generate_asset")
@require_POST
def product_generate(request, public_id):
    """ "Generate 3D" on the product page; "Upload GLB" from an artist or the brand's CAD (P6-T11)."""
    product = catalog.console_product(public_id)
    if product is None:
        raise Http404
    try:
        if "file" in request.FILES:
            version = services.upload_glb(product=product, upload=request.FILES["file"],
                                          origin=request.POST.get("origin", "ARTIST"),
                                          rescale="rescale" in request.POST, actor=request.user,
                                          request=request)  # fmt: skip
            _say(request, messages.SUCCESS, "control.assets.uploaded")
            return redirect("control:asset_version", public_id=version.public_id)
        job = services.request_generation(product=product, actor=request.user, request=request)
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
        return redirect("control:catalog_product", public_id=public_id)
    if job.error_code:
        _say(request, messages.ERROR, f"control.assets.job_error.{job.error_code}")
    else:
        _say(request, messages.SUCCESS, "control.assets.queued")
    return redirect("control:asset_jobs")


@staff_required("assets.view_assetgenerationjob")
def job_list(request):
    status = request.GET.get("status", "")
    page = Paginator(assets.jobs(status=status), 50).get_page(request.GET.get("page"))
    context = {"jobs": page, "status": status, "statuses": JobStatus.values, "stats": assets.job_stats()}
    return render(request, "control/pages/assets/jobs.html", context)


@staff_required("assets.generate_asset")
def bulk(request):
    """Generate 3D for every eligible product of a brand and/or category at once (founder 2026-10-02)."""
    result = None
    if request.method == "POST":
        brand = catalog.brand(request.POST.get("brand", ""))
        category = catalog.category(request.POST.get("category", ""))
        if brand is None and category is None:
            _say(request, messages.ERROR, "control.assets.error.pick_scope")
        else:
            result = services.bulk_generate(brand=brand, category=category, actor=request.user, request=request)
    context = {
        "brands": catalog.console_brands("", "ACTIVE"),
        "categories": catalog.console_categories(),
        "result": result,
        "kinds": services.enabled_kinds(),
    }
    return render(request, "control/pages/assets/bulk.html", context)


# --- Settings, kind rules, GPU service, model registry (Super Admin)

SETTING_FIELDS = ("triangles_low", "triangles_high", "bytes_low", "bytes_high", "texture_low", "texture_high",
                  "dimension_tolerance_pct", "floating_part_pct", "max_jobs_per_product_per_day",
                  "auto_select_batch", "sprite_min_px")  # fmt: skip


@staff_required("assets.change_assetsettings")
def settings_page(request):
    if request.method == "POST":
        data = request.POST
        try:
            if data.get("action") == "profile":
                profile = assets.profiles().filter(pk=data.get("profile")).first()
                if profile is None:
                    raise Http404
                size = data.get("default_size_mm", "").strip()
                services.save_profile(profile=profile, values={
                    "enabled": "enabled" in data, "tryon_mode": data.get("tryon_mode", ""),
                    "scale_dimension": data.get("scale_dimension", ""), "scale_axis": data.get("scale_axis", "X"),
                    "default_size_mm": size or None, "anchor": data.get("anchor", ""),
                    "occluder": data.get("occluder", ""), "use_temple_template": "use_temple_template" in data,
                    "live_enabled": "live_enabled" in data,
                    "default_offset_mm": _floats(data.get("default_offset_mm") or "0 0 0"),
                    "default_rotation_deg": _floats(data.get("default_rotation_deg") or "0 0 0"),
                }, actor=request.user, request=request)  # fmt: skip
            else:
                values = {name: data.get(name, "") for name in SETTING_FIELDS}
                values["auto_select_enabled"] = "auto_select_enabled" in data
                values["auto_publish_sprites"] = "auto_publish_sprites" in data
                services.save_settings(values=values, actor=request.user, request=request)
        except (DomainError, ValueError, ArithmeticError) as exc:
            key = _error_key(exc) if isinstance(exc, DomainError) else "control.assets.error.invalid"
            _say(request, messages.ERROR, key)
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:asset_settings")
    context = {
        "settings": services.settings_row(),
        "profiles": assets.profiles(),
        "dimensions": catalog.dimension_keys(),
        "anchors": Anchor.values,
        "occluders": Occluder.values,
        "axes": ScaleAxis.values,
    }
    return render(request, "control/pages/assets/settings.html", context)


@staff_required("assets.change_gpuserviceconfig")
@reauth_required
def gpu_service(request):
    if request.method == "POST" and request.POST.get("action") == "check":
        result = services.check_gpu(actor=request.user, request=request)
        level, key = (
            (messages.SUCCESS, "control.gpu.check_ok") if result["ok"] else (messages.ERROR, "control.gpu.check_failed")
        )
        _say(request, level, key, detail=result["detail"])
        return redirect("control:gpu_service")
    if request.method == "POST":
        data = request.POST
        try:
            services.save_gpu_config(
                enabled=data.get("enabled") == "1", base_url=data.get("base_url", ""), secret=data.get("secret", ""),
                timeouts={name: data.get(name, "0") for name in ("timeout_bg_seconds", "timeout_3d_seconds",
                                                                  "timeout_vton_seconds")},
                cost_per_gpu_second=data.get("cost_per_gpu_second", "0") or "0",
                cost_currency=data.get("cost_currency", "USD"), actor=request.user, request=request,
            )  # fmt: skip
        except (DomainError, ValueError, ArithmeticError) as exc:
            key = _error_key(exc) if isinstance(exc, DomainError) else "control.assets.error.invalid"
            _say(request, messages.ERROR, key)
        else:
            _say(request, messages.SUCCESS, "control.gpu.saved")
        return redirect("control:gpu_service")
    context = {"config": assets.gpu_config(), "currencies": [c for c in l10n.console_currencies() if c.enabled]}
    return render(request, "control/pages/assets/gpu.html", context)


@staff_required("assets.change_modelregistryentry")
@reauth_required
def model_registry(request):
    if request.method == "POST":
        data = request.POST
        entry = assets.registry().filter(pk=data.get("entry")).first() if data.get("entry") else None
        try:
            services.save_model_entry(entry=entry, values={
                "purpose": data.get("purpose", ""), "name": data.get("name", ""), "version": data.get("version", ""),
                "checksum": data.get("checksum", ""), "source_url": data.get("source_url", ""),
                "code_licence": data.get("code_licence", ""), "weights_licence": data.get("weights_licence", ""),
                "territory_notes": data.get("territory_notes", ""),
                "commercial_allowed": "commercial_allowed" in data, "is_active": "is_active" in data,
            }, actor=request.user, request=request)  # fmt: skip
        except DomainError as exc:
            _say(request, messages.ERROR, _error_key(exc))
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:model_registry")
    context = {"entries": assets.registry(), "purposes": ModelPurpose.values}
    return render(request, "control/pages/assets/registry.html", context)
