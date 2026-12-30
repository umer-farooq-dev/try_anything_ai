"""Control console → Photo try-on (Phase 8): the GPU queue dashboard (counts, cost per result, failure reasons,
model versions — metadata only, staff never see a shopper's photo) and the photo try-on settings."""

from decimal import Decimal, InvalidOperation

import waffle
from django.contrib import messages
from django.shortcuts import redirect, render
from waffle.models import Switch

from apps.core import crypto
from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.tryon import services as tryon_services
from apps.tryon import vton
from apps.tryon.enums import PhotoViews
from apps.tryon.models import PHOTO_PROVIDERS
from apps.tryon.services import AI_PROVIDER_DEFAULTS

from .access import staff_required
from .assets import _error_key, _say

DAYS = (1, 7, 30)
INTS = {"max_upload_mb": (1, 20), "min_side_px": (256, 2048), "max_pixels": (1_000_000, 100_000_000),
        "upload_ttl_hours": (1, 72), "reuse_ttl_days": (1, 90), "result_ttl_days": (1, 365), "max_attempts": (1, 5),
        "queue_wait_limit_seconds": (10, 3600), "countdown_seconds": (1, 10),
        "capture_max_px": (720, 4096), "gemini_timeout_seconds": (10, 600)}  # fmt: skip
DECIMALS = {"expected_gpu_seconds": ("1", "600"), "daily_gpu_spend_cap": ("0", "100000"),
            "gpu_price_per_second": ("0", "1"), "guide_min_height": ("0.3", "0.95"),
            "guide_max_height": ("0.5", "1"), "guide_level": ("0.01", "0.3"), "guide_arms": ("0", "0.3"),
            "guide_visibility": ("0.1", "0.99"), "guide_hold_seconds": ("0.5", "5"),
            "guide_upper_min_height": ("0.2", "0.9"), "guide_upper_max_height": ("0.3", "1"),
            "capture_quality": ("0.5", "1"), "gemini_cost_per_image": ("0", "10")}  # fmt: skip
STEPS = {"gpu_price_per_second": "0.000001", "gemini_cost_per_image": "0.0001"}


TEXTS = ("provider", "gemini_model", "gemini_prompt", "test_mode", "views", "back_prompt",
         "back_guess_prompt")  # fmt: skip # the API key is write-only and never audited


def _gemini(row, data) -> None:
    """Provider choice and the Gemini key/model/prompt; a new key is stored encrypted (ADR-031)."""
    if data.get("provider", row.provider) not in dict(PHOTO_PROVIDERS):
        raise ValueError("provider")
    model, prompt = data.get("gemini_model", "").strip(), data.get("gemini_prompt", "").strip()
    if not model or len(model) > 80 or not model.replace("-", "").replace(".", "").replace("_", "").isalnum():
        raise ValueError("gemini_model")
    if not prompt:
        raise ValueError("gemini_prompt")
    if key := data.get("gemini_api_key", "").strip():
        row.gemini_api_key_encrypted = crypto.encrypt(key)
    row.provider, row.gemini_model, row.gemini_prompt = data.get("provider", row.provider), model, prompt
    if row.provider == "GEMINI" and not row.has_gemini_key:
        raise ValueError("gemini_api_key")
    if row.provider in AI_PROVIDER_DEFAULTS and not tryon_services.ai_provider(row.provider).has_key:
        raise ValueError("ai_provider_key")  # set the key first in System settings → AI providers


def _views(row, data) -> None:
    """ADR-040: front only, or front and back, and the two back prompts ({garment_type} placeholder)."""
    if data.get("views", row.views) not in PhotoViews.values:
        raise ValueError("views")
    back, guess = data.get("back_prompt", row.back_prompt).strip(), data.get("back_guess_prompt",
                                                                             row.back_guess_prompt).strip()  # fmt: skip
    if not back or not guess:
        raise ValueError("back_prompt")
    row.views, row.back_prompt, row.back_guess_prompt = data.get("views", row.views), back, guess


@staff_required("tryon.view_tryonjob")
def queue(request):
    days = int(request.GET["days"]) if request.GET.get("days", "").isdigit() else 7
    days = days if days in DAYS else 7
    context = {"stats": vton.queue_stats(days=days), "days": days, "day_options": DAYS,
               "enabled": waffle.switch_is_active(vton.SWITCH)}  # fmt: skip
    return render(request, "control/pages/tryon/photo_queue.html", context)


@staff_required("tryon.change_vtonsettings")
def settings_page(request):
    row = vton.settings_row()
    if request.method == "POST":
        try:
            before = {name: str(getattr(row, name)) for name in [*INTS, *DECIMALS, *TEXTS]}
            for name, (low, high) in INTS.items():
                value = int(request.POST.get(name, ""))
                if not low <= value <= high:
                    raise ValueError(name)
                setattr(row, name, value)
            for name, (low_d, high_d) in DECIMALS.items():
                number = Decimal(request.POST.get(name, ""))
                if not Decimal(low_d) <= number <= Decimal(high_d):
                    raise ValueError(name)
                setattr(row, name, number)
            if row.guide_min_height >= row.guide_max_height:
                raise ValueError("guide_max_height")
            if row.guide_upper_min_height >= row.guide_upper_max_height:
                raise ValueError("guide_upper_max_height")
            _gemini(row, request.POST)
            row.test_mode = request.POST.get("test_mode") == "on"
            _views(row, request.POST)
            if request.POST.get("enabled") == "on" and not vton.licence_ready(row):
                raise ValueError("licence")  # ADR-040: never switch shoppers onto a model that would be blocked
        except (ValueError, InvalidOperation) as exc:
            if str(exc) == "licence":
                _say(request, messages.ERROR, "control.photo.error.licence", model=vton.hosted_model(row))
            else:
                _say(request, messages.ERROR, "control.photo.error.ai_provider_key" if str(exc) == "ai_provider_key"
                     else "control.assets.error.invalid")  # fmt: skip
            return redirect("control:photo_settings")
        row.updated_by = request.user
        row.save()
        enabled = request.POST.get("enabled") == "on"
        Switch.objects.update_or_create(name=vton.SWITCH, defaults={"active": enabled})
        record_audit(action="tryon.photo_settings", target_type="tryon.vtonsettings", target_public_id="1",
                     actor=request.user, before=before,
                     after={name: str(getattr(row, name)) for name in before} | {"enabled": enabled},
                     request=request)  # fmt: skip
        _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:photo_settings")
    fields: list[tuple] = [(name, low, high, getattr(row, name), "1") for name, (low, high) in INTS.items()]
    fields += [(name, low, high, getattr(row, name), STEPS.get(name, "0.01")) for name, (low, high) in DECIMALS.items()]
    return render(request, "control/pages/tryon/photo_settings.html",
                  {"fields": fields, "enabled": waffle.switch_is_active(vton.SWITCH), "row": row,
                   "licence_model": vton.hosted_model(row), "licence_ready": vton.licence_ready(row),
                   "view_choices": PhotoViews.values, "back_capable": row.provider in vton.BACK_PROVIDERS,
                   "hosted_providers": [(kind, f"control.photo.provider.{kind.lower()}")
                                        for kind in AI_PROVIDER_DEFAULTS]})  # fmt: skip


@staff_required("tryon.change_vtonsettings")
def ai_providers(request):
    """ADR-039: keys (write-only, encrypted), model ids, prompts and options of the hosted photo try-on APIs."""
    from apps.tryon.enums import AiProviderKind

    if request.method == "POST":
        kind = request.POST.get("kind", "")
        try:
            tryon_services.save_ai_provider(kind=kind, data=request.POST, actor=request.user, request=request)
        except DomainError as exc:
            _say(request, messages.ERROR, _error_key(exc))
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:ai_providers")
    from apps.assets import services as assets

    rows = [(kind, label, tryon_services.ai_provider(kind)) for kind, label in AiProviderKind.choices]
    cards = [{"kind": kind, "label": label, "row": row,
              "licensed": assets.licence_block("VTON", row.model, "api", "") == "",
              "options": [(name, allowed, str(row.options.get(name, allowed[0])))
                          for name, allowed in tryon_services.AI_PROVIDER_OPTIONS[kind].items()]}
             for kind, label, row in rows]  # fmt: skip
    settings_row = vton.settings_row()
    context = {"cards": cards, "active": settings_row.provider, "gemini_ready": settings_row.has_gemini_key}
    return render(request, "control/pages/tryon/ai_providers.html", context)
