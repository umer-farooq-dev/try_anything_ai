"""Control console → Photo try-on (Phase 8): the GPU queue dashboard (counts, cost per result, failure reasons,
model versions — metadata only, staff never see a shopper's photo) and the photo try-on settings."""

from decimal import Decimal, InvalidOperation

import waffle
from django.contrib import messages
from django.shortcuts import redirect, render
from waffle.models import Switch

from apps.core import crypto
from apps.core.services import record_audit
from apps.tryon import vton

from .access import staff_required
from .assets import _say

DAYS = (1, 7, 30)
INTS = {"max_upload_mb": (1, 20), "min_side_px": (256, 2048), "max_pixels": (1_000_000, 100_000_000),
        "upload_ttl_hours": (1, 72), "reuse_ttl_days": (1, 90), "result_ttl_days": (1, 365), "max_attempts": (1, 5),
        "queue_wait_limit_seconds": (10, 3600), "countdown_seconds": (1, 10),
        "capture_max_px": (720, 4096), "gemini_timeout_seconds": (10, 600)}  # fmt: skip
DECIMALS = {"expected_gpu_seconds": ("1", "600"), "daily_gpu_spend_cap": ("0", "100000"),
            "gpu_price_per_second": ("0", "1"), "guide_min_height": ("0.3", "0.95"),
            "guide_max_height": ("0.5", "1"), "guide_level": ("0.01", "0.3"), "guide_arms": ("0", "0.3"),
            "guide_visibility": ("0.1", "0.99"), "guide_hold_seconds": ("0.5", "5"),
            "capture_quality": ("0.5", "1")}  # fmt: skip


TEXTS = ("provider", "gemini_model", "gemini_prompt")  # the API key is write-only and never audited


def _gemini(row, data) -> None:
    """Provider choice and the Gemini key/model/prompt; a new key is stored encrypted (ADR-031)."""
    if data.get("provider", row.provider) not in ("GPU_SERVICE", "GEMINI"):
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
            _gemini(row, request.POST)
        except (ValueError, InvalidOperation):
            _say(request, messages.ERROR, "control.assets.error.invalid")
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
    fields += [(name, low, high, getattr(row, name), "0.000001" if name == "gpu_price_per_second" else "0.01")
               for name, (low, high) in DECIMALS.items()]  # fmt: skip
    return render(request, "control/pages/tryon/photo_settings.html",
                  {"fields": fields, "enabled": waffle.switch_is_active(vton.SWITCH), "row": row})  # fmt: skip
