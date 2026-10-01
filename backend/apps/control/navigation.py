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
        "control.nav.settings",
        (
            Item("control.nav.admins", "iconoir-user-crown", "control:admins", "accounts.manage_staff"),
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
                "control.nav.bot_protection",
                "iconoir-shield",
                "control:bot_protection",
                "accounts.change_captchaconfig",
            ),
        ),
    ),
)


def visible_nav(user) -> list[Group]:
    groups = []
    for group in NAV:
        items = tuple(item for item in group.items if item.perm is None or user.has_perm(item.perm))
        if items:
            groups.append(Group(group.label, items))
    return groups
