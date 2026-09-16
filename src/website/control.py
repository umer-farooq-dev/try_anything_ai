from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from src.configuration.audit import AuditEvent
from src.configuration.services import public_configuration


@login_required
def dashboard(request):
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm("configuration.view_siteconfiguration"):
        raise PermissionDenied
    AuditEvent.objects.create(
        actor_id_snapshot=str(request.user.pk), action="control.overview.viewed",
        target="site_configuration", trace_id=getattr(request, "request_id", ""),
    )
    return render(request, "control/dashboard.html", {
        "configuration": public_configuration(), "environment": settings.ENVIRONMENT,
    })
