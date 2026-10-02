"""Creates the fixed pages (docs/04 §14) as DRAFT with starter text, only where missing. Staff edit the wording in
Content → Pages and publish; legal text must be reviewed before publishing. Re-running never overwrites a page."""

from django.core.management.base import BaseCommand

from apps.content import services
from apps.content.enums import PageKind
from apps.content.models import ContentPage

PAGES = {
    "terms": (
        PageKind.LEGAL,
        "Terms of use",
        "You must be 18 or older to use this site. Draft — replace before publishing.",
    ),
    "privacy": (
        PageKind.LEGAL,
        "Privacy policy",
        "How we collect and use your data. Draft — replace before publishing.",
    ),
    "cookies": (
        PageKind.LEGAL,
        "Cookies and analytics",
        "Essential cookies keep the site working. Analytics run only if you allow them. "
        "Draft — replace before publishing.",
    ),
    "affiliate-disclosure": (
        PageKind.LEGAL,
        "Affiliate disclosure",
        "We may earn a commission when you buy through our links. Prices are set by the shops.",
    ),
    "refund": (PageKind.LEGAL, "Refund policy", "Draft — replace before publishing."),
    "bot": (
        PageKind.INFO,
        "About our crawler",
        "TryAnythingBot reads public product pages to show them on this site. It follows robots.txt, waits between "
        "requests and never bypasses blocks. Shop owners can ask us to remove their products; we act within 24 hours.",
    ),
}


class Command(BaseCommand):
    help = "Create missing fixed content pages as drafts."

    def handle(self, *args, **options):
        created = 0
        for slug, (kind, title, body) in PAGES.items():
            if not ContentPage.objects.filter(slug=slug).exists():
                version = "1" if kind == PageKind.LEGAL else ""
                services.save_page(slug=slug, kind=kind, title=title, body=body, policy_version=version)
                created += 1
        self.stdout.write(f"{created} page(s) created as drafts")
