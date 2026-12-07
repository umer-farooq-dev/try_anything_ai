"""Control console → 3D assets → Live try-on (Phase 7): tuning (no number lives in code), the start/render/complete
dashboard, shopper alignment reports and the per-device QA matrix. Labels are translation keys."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.assets import selectors as assets
from apps.core.exceptions import DomainError
from apps.tryon import selectors as tryon
from apps.tryon import services
from apps.tryon.enums import DEVICE_CHECKS, DeviceClass
from apps.tryon.models import AlignmentReport, default_anchor_points

from .access import staff_required
from .assets import _error_key, _floats, _say

SETTING_FIELDS = [*services.INT_LIMITS, *services.DECIMAL_LIMITS]
REPORT_DAYS = (1, 7, 30, 90)


@staff_required("tryon.change_livesettings")
def settings_page(request):
    row = services.settings_row()
    if request.method == "POST":
        data = request.POST
        try:
            values: dict = {name: data.get(name, "") for name in SETTING_FIELDS}
            values.update(
                {name: _floats(data.get(name, ""), length) for name, length in services.VECTOR_FIELDS.items()}
            )
            values["anchor_points"] = {key: _floats(data.get(f"anchor_{key}", "")) for key in default_anchor_points()}
            values["face_model_url"] = data.get("face_model_url", "")
            values["hand_model_url"] = data.get("hand_model_url", "")
            if any(f"garment_{name}" in data for name in services.GARMENT_FIT_FIELDS):  # absent → keep current fit
                values["garment_fit"] = {name: data.get(f"garment_{name}", "") for name in services.GARMENT_FIT_FIELDS}
            services.save_settings(data=values, actor=request.user, request=request)
        except (DomainError, ValueError, ArithmeticError) as exc:
            _say(
                request,
                messages.ERROR,
                _error_key(exc) if isinstance(exc, DomainError) else "control.assets.error.invalid",
            )
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:live_settings")
    vectors = {name: " ".join(f"{v:g}" for v in getattr(row, name)) for name in services.VECTOR_FIELDS}
    anchors = [(key, " ".join(f"{v:g}" for v in row.anchor_points.get(key, default)))
               for key, default in default_anchor_points().items()]  # fmt: skip
    return render(request, "control/pages/assets/live_settings.html",
                  {"settings": row, "vectors": vectors, "anchors": anchors,
                   "garment_fit": row.garment_fit})  # fmt: skip


@staff_required("tryon.view_tryonsession")
def report(request):
    days = int(request.GET.get("days", 7)) if request.GET.get("days", "7").isdigit() else 7
    days = days if days in REPORT_DAYS else 7
    context = {"stats": tryon.session_stats(days=days), "days": days, "day_options": REPORT_DAYS,
               "reports": tryon.alignment_reports()[:100]}  # fmt: skip
    return render(request, "control/pages/assets/live_report.html", context)


@staff_required("tryon.change_alignmentreport")
@require_POST
def resolve_report(request, pk: int):
    found = AlignmentReport.objects.filter(pk=pk).first()
    if found is None:
        raise Http404
    services.resolve_alignment(report=found, actor=request.user, request=request)
    _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:live_report")


@staff_required("tryon.view_devicecheck")
def device_checks(request, public_id):
    version = assets.version(public_id)
    if version is None:
        raise Http404
    if request.method == "POST":
        if not request.user.has_perm("tryon.add_devicecheck"):
            raise Http404
        data = request.POST
        try:
            services.save_device_check(version=version, device_class=data.get("device_class", ""),
                                       device_name=data.get("device_name", ""),
                                       results={key: key in data for key in DEVICE_CHECKS},
                                       measured_fps=data.get("measured_fps", ""), notes=data.get("notes", ""),
                                       actor=request.user, request=request)  # fmt: skip
        except (DomainError, ValueError, ArithmeticError) as exc:
            _say(
                request,
                messages.ERROR,
                _error_key(exc) if isinstance(exc, DomainError) else "control.assets.error.invalid",
            )
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:live_devices", public_id=public_id)
    context = {"version": version, "checks": tryon.device_checks(version), "check_keys": DEVICE_CHECKS,
               "device_classes": DeviceClass.values}  # fmt: skip
    return render(request, "control/pages/assets/live_devices.html", context)
