import json

from django.contrib import messages
from django.shortcuts import redirect, render

from apps.content import site_services
from apps.content.models import NavigationMenu, PageLayout, SiteIdentity
from apps.core.exceptions import DomainError

from .access import reauth_required, staff_required
from .forms import NavigationMenuForm, PageLayoutForm, SiteIdentityForm


def _error(exc):
    codes = [code for values in exc.fields.values() for code in values]
    return f"control.site.error.{codes[0]}" if codes else "control.site.error.invalid"


@staff_required("content.change_siteidentity")
@reauth_required
def identity(request):
    identity_row, _ = SiteIdentity.objects.get_or_create(pk=1)
    if request.method == "POST":
        form = SiteIdentityForm(request.POST)
        if form.is_valid():
            site_services.save_identity(actor=request.user, **form.cleaned_data)
            messages.success(request, "Site identity saved.")
            return redirect("control:site_identity")
    else:
        form = SiteIdentityForm(initial={field: getattr(identity_row, field) for field in SiteIdentityForm.base_fields})
    return render(request, "control/pages/site/identity.html", {"form": form, "identity": identity_row})


@staff_required("content.change_navigationmenu")
def navigation(request):
    row = None
    if request.method == "POST":
        form = NavigationMenuForm(request.POST)
        if form.is_valid():
            try:
                row = site_services.save_navigation(
                    actor=request.user, publish=request.POST.get("action") == "publish", **form.cleaned_data
                )
            except DomainError as exc:
                form.add_error(None, _error(exc))
            else:
                messages.success(request, "Navigation version saved.")
                return redirect("control:site_navigation")
    else:
        row = NavigationMenu.objects.order_by("-updated_at").first()
        form = NavigationMenuForm(
            initial={
                "location": row.location if row else "header",
                "version": row.version if row else 1,
                "items_json": json.dumps(row.items if row else [], indent=2),
            }
        )
    return render(
        request,
        "control/pages/site/navigation.html",
        {"form": form, "rows": NavigationMenu.objects.order_by("location", "-version")},
    )


@staff_required("content.change_pagelayout")
def layouts(request):
    if request.method == "POST":
        form = PageLayoutForm(request.POST)
        if form.is_valid():
            try:
                site_services.save_layout(
                    actor=request.user, publish=request.POST.get("action") == "publish", **form.cleaned_data
                )
            except DomainError as exc:
                form.add_error(None, _error(exc))
            else:
                messages.success(request, "Page layout version saved.")
                return redirect("control:site_layouts")
    else:
        row = PageLayout.objects.order_by("-updated_at").first()
        form = PageLayoutForm(
            initial={
                "slug": row.slug if row else "home",
                "version": row.version if row else 1,
                "sections_json": json.dumps(row.sections if row else [], indent=2),
            }
        )
    return render(
        request,
        "control/pages/site/layouts.html",
        {"form": form, "rows": PageLayout.objects.order_by("slug", "-version")},
    )
