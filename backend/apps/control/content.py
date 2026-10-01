"""Control console → Content (P2-T15): pages (INFO, LEGAL) and email templates, with translations.

LEGAL pages need content.manage_legal_pages + a recent sign-in (docs/09 §3); publishing `terms`/`privacy` also
publishes their version as the consent policy version (P2-T07 ↔ docs/04 §14).
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts import services as accounts_services
from apps.accounts.enums import ConsentPurpose
from apps.content import selectors as content
from apps.content import services as content_services
from apps.content.enums import PageKind
from apps.core.exceptions import DomainError
from apps.localization import selectors as l10n

from .access import reauth_response, staff_required

LEGAL_CONSENT = {"terms": ConsentPurpose.TERMS, "privacy": ConsentPurpose.PRIVACY}


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code, **params))


def _error_key(error: DomainError) -> str:
    codes = [code for values in error.fields.values() for code in values]
    return f"control.content.error.{codes[0]}" if codes else "control.content.error.invalid"


def _translation_languages():
    default_language = l10n.defaults()[0]
    return [lang for lang in l10n.console_languages() if lang.code != default_language]


def _pick_language(request):
    languages = _translation_languages()
    code = request.GET.get("lang") or request.POST.get("lang") or (languages[0].code if languages else "")
    return languages, next((lang for lang in languages if lang.code == code), None)


# --- Pages


@staff_required("content.view_contentpage")
def pages(request):
    return render(request, "control/pages/content/pages.html", {"pages": content.console_pages()})


@staff_required("content.change_contentpage")
def page_edit(request, slug=None):
    page = get_object_or_404(content.console_pages(), slug=slug) if slug else None
    languages, language = _pick_language(request)
    legal = (page is not None and page.kind == PageKind.LEGAL) or request.POST.get("kind") == PageKind.LEGAL
    if legal and not request.user.has_perm("content.manage_legal_pages"):
        raise PermissionDenied
    if request.method == "POST":
        if legal and (response := reauth_response(request)):
            return response
        action = request.POST.get("action", "save")
        try:
            if action == "save":
                page = content_services.save_page(
                    slug=request.POST.get("slug", ""),
                    kind=request.POST.get("kind", ""),
                    title=request.POST.get("title", ""),
                    body=request.POST.get("body", ""),
                    policy_version=request.POST.get("policy_version", ""),
                    page=page,
                    actor=request.user,
                )
            elif page is not None and action in ("publish", "unpublish"):
                content_services.set_page_published(page=page, published=action == "publish", actor=request.user)
                if action == "publish" and page.kind == PageKind.LEGAL and page.slug in LEGAL_CONSENT:
                    accounts_services.set_consent_policy(
                        purpose=LEGAL_CONSENT[page.slug],
                        version=page.policy_version,
                        actor=request.user,
                        request=request,
                    )
            elif page is not None and language is not None and action in ("translate", "translate_publish"):
                row = content_services.save_page_translation(
                    page=page,
                    language=language,
                    title=request.POST.get("t_title", ""),
                    body=request.POST.get("t_body", ""),
                    actor=request.user,
                )
                if action == "translate_publish":
                    content_services.publish_page_translation(row=row, actor=request.user)
        except DomainError as error:
            _say(request, messages.ERROR, _error_key(error))
            if page is None:
                return redirect("control:content_page_new")
        else:
            _say(request, messages.SUCCESS, "control.content.saved")
        url = redirect("control:content_page_edit", slug=page.slug) if page else redirect("control:content_pages")
        if language is not None and page is not None:
            url["Location"] += f"?lang={language.code}"
        return url
    context = {
        "page": page,
        "kinds": PageKind.values,
        "languages": languages,
        "language": language,
        "translation": content.page_translation(page, language) if page and language else None,
        "can_legal": request.user.has_perm("content.manage_legal_pages"),
    }
    return render(request, "control/pages/content/page_form.html", context)


# --- Email templates


@staff_required("content.view_emailtemplate")
def emails(request):
    return render(request, "control/pages/content/emails.html", {"templates": content.console_email_templates()})


@staff_required("content.change_emailtemplate")
def email_edit(request, key):
    template = get_object_or_404(content.console_email_templates(), key=key)
    languages, language = _pick_language(request)
    if request.method == "POST":
        action = request.POST.get("action", "save")
        try:
            if action == "save":
                content_services.save_email_template(
                    template=template,
                    subject=request.POST.get("subject", ""),
                    body=request.POST.get("body", ""),
                    actor=request.user,
                )
            elif language is not None and action in ("translate", "translate_publish"):
                row = content_services.save_email_translation(
                    template=template,
                    language=language,
                    subject=request.POST.get("t_subject", ""),
                    body=request.POST.get("t_body", ""),
                    actor=request.user,
                )
                if action == "translate_publish":
                    content_services.publish_email_translation(row=row, actor=request.user)
        except DomainError as error:
            placeholders = ", ".join(
                "{" + name + "}" for name in error.details.get("placeholders", template.placeholders)
            )
            _say(request, messages.ERROR, _error_key(error), placeholders=placeholders)
        else:
            _say(request, messages.SUCCESS, "control.content.saved")
        response = redirect("control:content_email_edit", key=template.key)
        if language is not None:
            response["Location"] += f"?lang={language.code}"
        return response
    context = {
        "template": template,
        "languages": languages,
        "language": language,
        "translation": content.email_translation(template, language) if language else None,
        "placeholders": ", ".join("{" + name + "}" for name in template.placeholders),
    }
    return render(request, "control/pages/content/email_form.html", context)
