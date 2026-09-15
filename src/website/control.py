from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from src.configuration.services import public_configuration


@login_required
def dashboard(request):
    if not request.user.is_active or not request.user.is_staff:
        raise PermissionDenied
    return render(request, "control/dashboard.html", {"configuration": public_configuration()})
