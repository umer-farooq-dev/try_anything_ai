"""Which design the shared allauth pages (/accounts/…: MFA, re-auth, password, email) render in.

Staff (signed in, or mid-sign-in on the control console) get the Rizz console layout; everyone else the Pixio website.
"""

AUTH_LAYOUTS = {"control": "control/auth_base.html", "storefront": "storefront/auth_base.html"}


def _is_staff(request) -> bool:
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return user.is_staff
    session = getattr(request, "session", None)
    if session is None or "account_login" not in session:
        return False
    from allauth.account.internal.stagekit import unstash_login  # a sign-in waiting for its TOTP step

    login = unstash_login(request, peek=True)
    return bool(login and login.user.is_staff)


def auth_theme(request):
    theme = "control" if request.path.startswith("/accounts/") and _is_staff(request) else "storefront"
    return {"auth_theme": theme, "auth_layout": AUTH_LAYOUTS[theme]}
