"""Console sidebar. Modules appear here in the phase that builds them (docs/08 §7)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    label: str  # translation key
    icon: str
    url_name: str
    perm: str | None = None


@dataclass(frozen=True)
class Group:
    label: str
    items: tuple[Item, ...]


NAV = (
    Group("control.nav.workspace", (Item("control.nav.dashboard", "iconoir-home-simple", "control:dashboard"),)),
    Group("control.nav.people", (Item("control.nav.users", "iconoir-group", "control:users", "accounts.view_user"),)),
    Group(
        "control.nav.system",
        (
            Item("control.nav.status", "iconoir-shield-check", "control:status"),
            Item("control.nav.activity", "iconoir-list", "control:activity", "core.view_auditevent"),
        ),
    ),
    Group(
        "control.nav.catalog",
        (
            Item("control.nav.products", "iconoir-shopping-bag", "control:catalog_products", "catalog.view_product"),
            Item("control.nav.brands", "iconoir-star", "control:catalog_brands", "catalog.view_brand"),
            Item("control.nav.categories", "iconoir-folder", "control:catalog_categories", "catalog.view_category"),
            Item("control.nav.duplicates", "iconoir-copy", "control:catalog_duplicates", "catalog.view_product"),
            Item("control.nav.homepage", "iconoir-home", "control:homepage", "catalog.change_homepage"),
            Item("control.nav.looks", "iconoir-sparks", "control:looks", "engagement.view_savedlook"),
        ),
    ),
    Group(
        "control.nav.reports",
        (
            Item(
                "control.nav.affiliate_clicks",
                "iconoir-cursor-pointer",
                "control:affiliate_clicks",
                "affiliate.view_affiliateclick",
            ),
            Item("control.nav.funnel", "iconoir-filter", "control:funnel", "analytics.view_dailyfunnel"),
        ),
    ),
    Group(
        "control.nav.partners_group",
        (
            Item("control.nav.partners", "iconoir-community", "control:partners", "partners.view_brandpartner"),
            Item("control.nav.takedowns", "iconoir-timer", "control:takedowns", "partners.view_brandpartner"),
        ),
    ),
    Group(
        "control.nav.sources_group",
        (
            Item("control.nav.sources", "iconoir-database", "control:sources", "ingestion.view_merchantsource"),
            Item("control.nav.source_health", "iconoir-heart", "control:source_health", "ingestion.view_importrun"),
            Item("control.nav.alerts", "iconoir-bell", "control:alerts", "ingestion.view_catalogalert"),
            Item(
                "control.nav.import_runs", "iconoir-refresh-double", "control:import_runs", "ingestion.view_importrun"
            ),
            Item(
                "control.nav.dead_letters",
                "iconoir-warning-triangle",
                "control:dead_letters",
                "ingestion.view_deadletterrecord",
            ),
        ),
    ),
    Group(
        "control.nav.content",
        (
            Item("control.nav.pages", "iconoir-page", "control:content_pages", "content.view_contentpage"),
            Item("control.nav.emails", "iconoir-mail", "control:content_emails", "content.view_emailtemplate"),
            Item(
                "control.nav.website_identity",
                "iconoir-edit-pencil",
                "control:site_identity",
                "content.change_siteidentity",
            ),
            Item(
                "control.nav.website_navigation",
                "iconoir-menu",
                "control:site_navigation",
                "content.change_navigationmenu",
            ),
            Item(
                "control.nav.website_layouts",
                "iconoir-layout-left",
                "control:site_layouts",
                "content.change_pagelayout",
            ),
        ),
    ),
    Group(
        "control.nav.localization",
        (
            Item("control.nav.languages", "iconoir-language", "control:l10n_languages", "localization.view_language"),
            Item(
                "control.nav.translations",
                "iconoir-translate",
                "control:l10n_translations_home",
                "localization.view_translation",
            ),
            Item("control.nav.review", "iconoir-check-circle", "control:l10n_review", "localization.view_translation"),
            Item("control.nav.currencies", "iconoir-coins", "control:l10n_currencies", "localization.view_currency"),
            Item("control.nav.rates", "iconoir-graph-up", "control:l10n_rates", "localization.view_currencyrate"),
            Item("control.nav.countries", "iconoir-globe", "control:l10n_countries", "localization.view_country"),
            Item(
                "control.nav.defaults",
                "iconoir-settings",
                "control:l10n_defaults",
                "localization.change_localizationsettings",
            ),
        ),
    ),
    Group(
        "control.nav.assets_group",
        (
            Item(
                "control.nav.asset_review", "iconoir-check-circle", "control:asset_review", "assets.view_assetversion"
            ),
            Item("control.nav.assets", "iconoir-box-3d-point", "control:assets", "assets.view_tryonasset"),
            Item("control.nav.asset_jobs", "iconoir-cpu", "control:asset_jobs", "assets.view_assetgenerationjob"),
            Item("control.nav.asset_bulk", "iconoir-flash", "control:asset_bulk", "assets.generate_asset"),
            Item(
                "control.nav.asset_settings",
                "iconoir-settings",
                "control:asset_settings",
                "assets.change_assetsettings",
            ),
            Item(
                "control.nav.model_registry",
                "iconoir-page-search",
                "control:model_registry",
                "assets.change_modelregistryentry",
            ),
            Item(
                "control.nav.live_report", "iconoir-stats-up-square", "control:live_report", "tryon.view_tryonsession"
            ),
            Item("control.nav.live_settings", "iconoir-camera", "control:live_settings", "tryon.change_livesettings"),
            Item("control.nav.garment3d", "iconoir-t-shirt", "control:garment3d", "tryon.change_livesettings"),
            Item("control.nav.photo_queue", "iconoir-cpu", "control:photo_queue", "tryon.view_tryonjob"),
            Item(
                "control.nav.photo_settings",
                "iconoir-camera",
                "control:photo_settings",
                "tryon.change_vtonsettings",
            ),
        ),
    ),
    Group(
        "control.nav.billing",
        (
            Item("control.nav.plans", "iconoir-crown", "control:plans", "subscriptions.view_plan"),
            Item(
                "control.nav.subscriptions",
                "iconoir-repeat",
                "control:billing_subscriptions",
                "subscriptions.view_subscription",
            ),
            Item("control.nav.invoices", "iconoir-page", "control:billing_invoices", "billing.view_invoice"),
        ),
    ),
    Group(
        "control.nav.settings",
        (
            Item("control.nav.admins", "iconoir-user-crown", "control:admins", "accounts.manage_staff"),
            Item("control.nav.roles", "iconoir-lock", "control:roles", "accounts.manage_staff"),
            Item(
                "control.nav.site_settings", "iconoir-settings", "control:site_settings", "catalog.change_sitesetting"
            ),
            Item("control.nav.gpu_service", "iconoir-server", "control:gpu_service", "assets.change_gpuserviceconfig"),
            Item("control.nav.ai_providers", "iconoir-key", "control:ai_providers", "tryon.change_vtonsettings"),
            Item(
                "control.nav.payment_gateways",
                "iconoir-credit-card",
                "control:payment_gateways",
                "billing.change_gatewayconfig",
            ),
            Item(
                "control.nav.login_providers",
                "iconoir-key",
                "control:login_providers",
                "accounts.change_loginproviderconfig",
            ),
            Item(
                "control.nav.consent_policies",
                "iconoir-page-edit",
                "control:consent_policies",
                "accounts.change_consentpolicy",
            ),
            Item(
                "control.nav.machine_translation",
                "iconoir-translate",
                "control:machine_translation",
                "localization.change_machinetranslationconfig",
            ),
            Item(
                "control.nav.partner_settings",
                "iconoir-settings",
                "control:partner_settings",
                "partners.change_partnersettings",
            ),
            Item(
                "control.nav.recommendations",
                "iconoir-light-bulb",
                "control:recommendations",
                "engagement.change_recommendationsettings",
            ),
            Item(
                "control.nav.bot_protection",
                "iconoir-shield",
                "control:bot_protection",
                "accounts.change_captchaconfig",
            ),
        ),
    ),
)


# Setup and technical pages (founder 2026-10-03: keep the everyday menu simple). They stay reachable under one
# collapsed "Advanced settings" section at the bottom of the sidebar.
ADVANCED = frozenset({
    "control:status", "control:activity", "control:source_health", "control:alerts", "control:import_runs",
    "control:dead_letters", "control:content_emails", "control:l10n_languages", "control:l10n_review",
    "control:l10n_currencies", "control:l10n_rates", "control:l10n_countries", "control:l10n_defaults",
    "control:asset_jobs", "control:asset_settings", "control:model_registry", "control:live_settings",
    "control:garment3d",
    "control:admins", "control:roles", "control:site_settings", "control:gpu_service", "control:ai_providers",
    "control:payment_gateways",
    "control:login_providers", "control:consent_policies", "control:machine_translation", "control:bot_protection",
    "control:recommendations", "control:partner_settings", "control:photo_settings",
})  # fmt: skip


def visible_nav(user, *, advanced: bool = False) -> list[Group]:
    """The everyday menu, or (advanced=True) the setup pages, each limited to what the user may open."""
    groups = []
    for group in NAV:
        items = tuple(item for item in group.items if (item.url_name in ADVANCED) == advanced
                      and (item.perm is None or user.has_perm(item.perm)))  # fmt: skip
        if items:
            groups.append(Group(group.label, items))
    return groups
