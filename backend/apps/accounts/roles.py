"""Staff roles = Django groups seeded from the docs/09 §3 matrix (P2-T10).

Each role lists `app_label.codename` permissions. Rows for apps that do not exist yet (catalog, assets, billing …)
are added in the phase that builds them; permissions whose model does not exist yet are skipped by the sync.
"""

SUPPORT = "Support"
PRODUCT_ADMIN = "Product Admin"
ASSET_REVIEWER = "Asset Reviewer"
BILLING_OPERATOR = "Billing Operator"
PARTNER_MANAGER = "Partner Manager"
SUPER_ADMIN = "Super Admin"

# Matrix rows (docs/09 §3) → permissions
VIEW_PEOPLE = ["accounts.view_user", "accounts.view_consentrecord", "accounts.view_usersessionmeta"]
MANAGE_USERS = ["accounts.change_user", "accounts.change_usersessionmeta"]  # suspend + revoke sessions (P2-T13)
LANGUAGES_AND_TRANSLATIONS = [
    f"localization.{action}_{model}"
    for model in ("language", "translationkey", "translation")
    for action in ("view", "add", "change")
]
COUNTRIES = ["localization.view_country", "localization.change_country"]
CURRENCIES_AND_RATES = [
    "localization.view_currency",
    "localization.add_currency",
    "localization.change_currency",
    "localization.view_currencyrate",
    "localization.add_currencyrate",
]
DEFAULTS = ["localization.change_localizationsettings"]  # +re-auth
CONTENT = [  # INFO pages and email templates (+ their translations)
    "content.view_contentpage",
    "content.add_contentpage",
    "content.change_contentpage",
    "content.view_emailtemplate",
    "content.change_emailtemplate",
]
LEGAL_PAGES = ["content.manage_legal_pages"]  # +re-auth
CATALOG = [  # brands, categories, products: edit + publish/archive through the product state machine
    f"catalog.{action}_{model}" for model in ("brand", "category", "product") for action in ("view", "add", "change")
]
SOURCES = [  # create / edit / submit / pause sources, fill in their policy facts, map categories, dead letters
    "ingestion.view_merchantsource",
    "ingestion.add_merchantsource",
    "ingestion.change_merchantsource",
    "ingestion.change_sourcepolicy",
    "ingestion.view_importrun",
    "ingestion.view_deadletterrecord",
    "ingestion.change_deadletterrecord",
    "ingestion.change_categorymapping",
    "ingestion.view_catalogalert",
    "ingestion.change_catalogalert",  # acknowledge (a PRICE_SPIKE releases its held offer)
]
SOURCES_VIEW = ["ingestion.view_merchantsource", "ingestion.view_importrun", "ingestion.view_catalogalert"]
SOURCE_POLICY_APPROVE = ["ingestion.approve_sourcepolicy"]  # +re-auth
TAKEDOWN = ["ingestion.takedown_merchantsource", "catalog.view_brand"]  # +re-auth; F10 for a source or a brand
HOMEPAGE = ["catalog.change_homepage"]  # Catalog → Home page (sections, hero, banners)
AFFILIATE_REPORT = ["affiliate.view_affiliateclick"]
SITE_SETTINGS = [  # +re-auth
    "accounts.manage_staff",  # System settings → Admins (add / edit / delete staff accounts)
    "accounts.change_loginproviderconfig",
    "accounts.change_captchaconfig",
    "accounts.change_consentpolicy",
    "localization.change_machinetranslationconfig",
    "catalog.change_sitesetting",
    "waffle.change_switch",
    "core.view_auditevent",
]

# Matrix row key (console label `control.roles.row.<key>`) → permissions; the read-only roles page shows these
MATRIX: dict[str, list[str]] = {
    "view_people": VIEW_PEOPLE,
    "manage_users": MANAGE_USERS,
    "languages_and_translations": LANGUAGES_AND_TRANSLATIONS,
    "countries": COUNTRIES,
    "currencies_and_rates": CURRENCIES_AND_RATES,
    "defaults": DEFAULTS,
    "content": CONTENT,
    "legal_pages": LEGAL_PAGES,
    "catalog": CATALOG,
    "sources": SOURCES,
    "sources_view": SOURCES_VIEW,
    "source_policy_approve": SOURCE_POLICY_APPROVE,
    "takedown": TAKEDOWN,
    "homepage": HOMEPAGE,
    "affiliate_report": AFFILIATE_REPORT,
    "site_settings": SITE_SETTINGS,
}

ROLES: dict[str, list[str]] = {
    SUPPORT: VIEW_PEOPLE + MANAGE_USERS,
    PRODUCT_ADMIN: LANGUAGES_AND_TRANSLATIONS + COUNTRIES + CONTENT + CATALOG + SOURCES + HOMEPAGE,
    ASSET_REVIEWER: [],
    BILLING_OPERATOR: ["accounts.view_user"] + CURRENCIES_AND_RATES,
    PARTNER_MANAGER: SOURCES_VIEW + TAKEDOWN + AFFILIATE_REPORT,
    SUPER_ADMIN: VIEW_PEOPLE
    + MANAGE_USERS
    + LANGUAGES_AND_TRANSLATIONS
    + COUNTRIES
    + CURRENCIES_AND_RATES
    + DEFAULTS
    + CONTENT
    + LEGAL_PAGES
    + CATALOG
    + SOURCES
    + SOURCE_POLICY_APPROVE
    + TAKEDOWN
    + HOMEPAGE
    + AFFILIATE_REPORT
    + SITE_SETTINGS,
}
