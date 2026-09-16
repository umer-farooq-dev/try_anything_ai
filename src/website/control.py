from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET

from src.configuration.audit import AuditEvent
from src.configuration.services import public_configuration


@login_required
@require_GET
def dashboard(request, template_name="index"):
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm("configuration.view_siteconfiguration"):
        raise PermissionDenied
    AuditEvent.objects.create(
        actor_id_snapshot=str(request.user.pk), action="control.overview.viewed",
        target="site_configuration", trace_id=getattr(request, "request_id", ""),
    )
    template = {
        "index": "control/rizz/pages/index.html",
        "ecommerce-index": "control/rizz/pages/ecommerce-index.html",
    }.get(template_name, "control/rizz/module.html")
    return render(request, template, {
        "configuration": public_configuration(), "environment": settings.ENVIRONMENT,
        "module_title": template_name.replace("-", " ").title(),
    })


@login_required
def legacy_dashboard(request):
    return redirect("website:control")
