"""Every email the system sends, declared once: key → placeholders + the first English text (seeded into
EmailTemplate on migrate; afterwards staff own the wording and translations in the control console)."""

EMAILS: dict[str, dict] = {
    "account.verify_email": {
        "placeholders": ["name", "site_name", "link"],
        "subject": "Confirm your email address",
        "body": "Hi {name},\n\nPlease confirm your email address for {site_name}.\n\n[Confirm my email]({link})\n\n"
        "If you did not create an account, you can ignore this email.",
    },
    "account.password_reset": {
        "placeholders": ["name", "site_name", "link"],
        "subject": "Reset your password",
        "body": "Hi {name},\n\nWe received a request to reset your {site_name} password.\n\n"
        "[Choose a new password]({link})\n\nIf you did not ask for this, you can ignore this email.",
    },
    "account.unknown_account": {
        "placeholders": ["site_name", "link"],
        "subject": "Sign-in request",
        "body": "Someone asked to reset a {site_name} password for this email address, but there is no account "
        "with it.\n\n[Create an account]({link})\n\nIf this was not you, you can ignore this email.",
    },
    "account.already_exists": {
        "placeholders": ["site_name", "link"],
        "subject": "You already have an account",
        "body": "Someone tried to sign up to {site_name} with this email address, which already has an account."
        "\n\nForgot your password? [Reset it]({link})\n\nIf this was not you, you can ignore this email.",
    },
    "security.password_changed": {
        "placeholders": ["name", "site_name"],
        "subject": "Your password was changed",
        "body": "Hi {name},\n\nThe password of your {site_name} account was just changed. "
        "If this was not you, reset your password right away.",
    },
    "security.password_set": {
        "placeholders": ["name", "site_name"],
        "subject": "A password was set on your account",
        "body": "Hi {name},\n\nA password was just set on your {site_name} account. "
        "If this was not you, reset your password right away.",
    },
    "security.email_changed": {
        "placeholders": ["name", "site_name"],
        "subject": "Your email address was changed",
        "body": "Hi {name},\n\nThe email address of your {site_name} account was just changed. "
        "If this was not you, contact us right away.",
    },
    "security.mfa_enabled": {
        "placeholders": ["name", "site_name"],
        "subject": "Two-factor authentication is on",
        "body": "Hi {name},\n\nTwo-factor authentication was just turned on for your {site_name} account.",
    },
    "security.mfa_disabled": {
        "placeholders": ["name", "site_name"],
        "subject": "Two-factor authentication is off",
        "body": "Hi {name},\n\nTwo-factor authentication was just turned off for your {site_name} account. "
        "If this was not you, reset your password right away.",
    },
    "security.recovery_codes": {
        "placeholders": ["name", "site_name"],
        "subject": "New recovery codes",
        "body": "Hi {name},\n\nNew two-factor recovery codes were just generated for your {site_name} account. "
        "The old codes no longer work.",
    },
    "security.account_connected": {
        "placeholders": ["name", "site_name", "provider"],
        "subject": "A sign-in method was added",
        "body": "Hi {name},\n\n{provider} sign-in was just connected to your {site_name} account.",
    },
    "security.account_disconnected": {
        "placeholders": ["name", "site_name", "provider"],
        "subject": "A sign-in method was removed",
        "body": "Hi {name},\n\n{provider} sign-in was just removed from your {site_name} account.",
    },
}

# allauth template prefix → (our key, which allauth context value is the {link})
ALLAUTH_EMAILS: dict[str, tuple[str, str | None]] = {
    "account/email/email_confirmation_signup": ("account.verify_email", "activate_url"),
    "account/email/email_confirmation": ("account.verify_email", "activate_url"),
    "account/email/password_reset_key": ("account.password_reset", "password_reset_url"),
    "account/email/unknown_account": ("account.unknown_account", "signup_url"),
    "account/email/account_already_exists": ("account.already_exists", "password_reset_url"),
    "account/email/password_changed": ("security.password_changed", None),
    "account/email/password_set": ("security.password_set", None),
    "account/email/email_changed": ("security.email_changed", None),
    "mfa/email/totp_activated": ("security.mfa_enabled", None),
    "mfa/email/totp_deactivated": ("security.mfa_disabled", None),
    "mfa/email/recovery_codes_generated": ("security.recovery_codes", None),
    "socialaccount/email/account_connected": ("security.account_connected", None),
    "socialaccount/email/account_disconnected": ("security.account_disconnected", None),
}
