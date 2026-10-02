from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache

from apps.core.services import ip_prefix

from . import services

PER_MINUTE = 60  # docs/05 §1.9: redirect /r/ 60/min per IP prefix


@never_cache
def follow(request, token):
    key = f"throttle:r:{ip_prefix(request.META.get('REMOTE_ADDR'))}"
    cache.add(key, 0, 60)
    if cache.incr(key) > PER_MINUTE:
        return redirect("website:redirect_error")
    destination = services.follow(request, token)
    if destination is None:
        return redirect("website:redirect_error")
    response = HttpResponseRedirect(destination)
    response["Referrer-Policy"] = "no-referrer"
    return response
