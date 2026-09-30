from django.contrib.auth.views import LoginView, LogoutView
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import formats, timezone

from apps.core import health
from apps.core.selectors import audit_events
from apps.localization import selectors as l10n

from .access import staff_required


class ControlLoginView(LoginView):
    # ponytail: plain Django password login for staff until allauth + mandatory TOTP land in P2-T10.
    template_name = "control/auth/login.html"
    redirect_authenticated_user = True


class ControlLogoutView(LogoutView):
    next_page = "control:login"


@staff_required()
def dashboard(request):
    return render(request, "control/pages/dashboard.html", {"summary": l10n.summary()})


@staff_required()
def status(request):
    checked_at = formats.date_format(timezone.localtime(), "DATETIME_FORMAT")
    return render(request, "control/pages/status.html", {"checks": health.readiness(), "checked_at": checked_at})


@staff_required("core.view_auditevent")
def activity(request):
    page = Paginator(audit_events(), 25).get_page(request.GET.get("page"))
    return render(request, "control/pages/activity.html", {"events": page})
