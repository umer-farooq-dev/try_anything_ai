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
PLANS = [  # plans, drafts, prices (Super Admin, docs/09 §3)
    "subscriptions.view_plan",
    "subscriptions.add_plan",
    "subscriptions.change_plan",
    "subscriptions.view_planversion",
    "subscriptions.change_planversion",
    "subscriptions.add_planprice",
    "subscriptions.change_planprice",
]
PLAN_PUBLISH = ["subscriptions.publish_planversion"]  # +re-auth, preview first
GATEWAYS = ["billing.view_gatewayconfig", "billing.change_gatewayconfig"]  # +re-auth
SUBSCRIPTIONS_VIEW = ["subscriptions.view_subscription", "billing.view_invoice", "billing.view_refund"]
RECONCILE = ["subscriptions.change_subscription"]
REFUND = ["billing.add_refund"]  # up to the threshold; above it waits for an approver
REFUND_APPROVE = ["billing.approve_refund"]  # +re-auth
ASSETS_VIEW = [
    "assets.view_tryonasset",
    "assets.view_assetversion",
    "assets.view_assetgenerationjob",
    "tryon.view_tryonsession",
    "tryon.view_devicecheck",
    "tryon.view_alignmentreport",
    "tryon.view_tryonjob",  # photo try-on queue: metadata only, never a picture
]
ASSET_GENERATE = ["assets.generate_asset"]
ASSET_REVIEW = [  # publish/rollback +re-auth
    "assets.review_assetversion",
    "assets.publish_assetversion",
    "tryon.add_devicecheck",
    "tryon.change_alignmentreport",
]
ASSET_SETTINGS = [  # Super Admin; GPU service and licence registry +re-auth
    "assets.change_assetsettings",
    "assets.change_kindprofile",
    "assets.change_gpuserviceconfig",
    "assets.change_modelregistryentry",
    "tryon.change_livesettings",
    "tryon.change_vtonsettings",
]
HOMEPAGE = ["catalog.change_homepage"]  # Catalog → Home page (sections, hero, banners)
AFFILIATE_REPORT = ["affiliate.view_affiliateclick"]
FUNNEL_REPORT = ["analytics.view_dailyfunnel"]
PARTNERS = [  # P11: partner records, agreements, reports, demo links, partner 3D files (+re-auth on writes)
    "partners.view_brandpartner",
    "partners.add_brandpartner",
    "partners.change_brandpartner",
    "partners.change_partneragreement",
    "partners.view_brandreport",
    "partners.add_brandreport",
]
SOURCE_MIGRATE = [
    "partners.add_sourcemigration",
    "partners.change_partnersettings",
]  # Super Admin (docs/05 §2.13)  # P10-T05 brand/product funnel
LOOKS_AND_RECOMMENDATIONS = [  # P10: editorial looks and the ranker's weights / on-off switch
    "engagement.view_savedlook",
    "engagement.add_savedlook",
    "engagement.change_savedlook",
    "engagement.delete_savedlook",
    "engagement.change_recommendationsettings",
]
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
    "assets_view": ASSETS_VIEW,
    "asset_generate": ASSET_GENERATE,
    "asset_review": ASSET_REVIEW,
    "asset_settings": ASSET_SETTINGS,
    "plans": PLANS,
    "plan_publish": PLAN_PUBLISH,
    "gateways": GATEWAYS,
    "subscriptions_view": SUBSCRIPTIONS_VIEW,
    "reconcile": RECONCILE,
    "refund": REFUND,
    "refund_approve": REFUND_APPROVE,
    "homepage": HOMEPAGE,
    "affiliate_report": AFFILIATE_REPORT,
    "funnel_report": FUNNEL_REPORT,
    "partners": PARTNERS,
    "source_migrate": SOURCE_MIGRATE,
    "looks_and_recommendations": LOOKS_AND_RECOMMENDATIONS,
    "site_settings": SITE_SETTINGS,
}

ROLES: dict[str, list[str]] = {
    SUPPORT: VIEW_PEOPLE + MANAGE_USERS + SUBSCRIPTIONS_VIEW,
    PRODUCT_ADMIN: LANGUAGES_AND_TRANSLATIONS
    + COUNTRIES
    + CONTENT
    + CATALOG
    + SOURCES
    + HOMEPAGE
    + ASSETS_VIEW
    + ASSET_GENERATE
    + FUNNEL_REPORT
    + LOOKS_AND_RECOMMENDATIONS,
    ASSET_REVIEWER: ASSETS_VIEW + ASSET_GENERATE + ASSET_REVIEW,
    BILLING_OPERATOR: ["accounts.view_user"] + CURRENCIES_AND_RATES + SUBSCRIPTIONS_VIEW + RECONCILE + REFUND,
    PARTNER_MANAGER: SOURCES_VIEW + TAKEDOWN + AFFILIATE_REPORT + FUNNEL_REPORT + PARTNERS,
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
    + ASSETS_VIEW
    + ASSET_GENERATE
    + ASSET_REVIEW
    + ASSET_SETTINGS
    + PLANS
    + PLAN_PUBLISH
    + GATEWAYS
    + SUBSCRIPTIONS_VIEW
    + RECONCILE
    + REFUND
    + REFUND_APPROVE
    + AFFILIATE_REPORT
    + FUNNEL_REPORT
    + LOOKS_AND_RECOMMENDATIONS
    + PARTNERS
    + SOURCE_MIGRATE
    + SITE_SETTINGS,
}
