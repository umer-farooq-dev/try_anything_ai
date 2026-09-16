# Supplied Rizz admin integration

The active admin uses the user's original Rizz Django templates from
`AdminDashboard/admindashboard/rizz`, not the old TradeX dashboard or the initial
simplified control shell. Canonical URL: `/control/`. `/dashboard/` redirects
there; staff login without a next URL resolves there through cross-auth.

Imported original base/layout, sidebar, topbar, footer, analytics dashboard,
ecommerce dashboard, login/logout, images and dashboard initialization scripts.
Rizz SCSS builds Bootstrap/app/icons CSS. Bootstrap 5.3.3, ApexCharts 3.49.1,
SimpleBar 6.2.7 and jsVectorMap 1.6.0 are locked in the UI package lockfile.
Run `npm ci --ignore-scripts` and `npm run build` from `ui/` to reproduce assets.

Integration adaptations:

- Static paths and template includes are namespaced under `control/`.
- Script loading is ordered once: Bootstrap, SimpleBar, app, then page libraries.
- Sidebar responsiveness uses the stylesheet's 1200px desktop breakpoint, so
  desktop widths such as the supplied 1366px screenshot show the full sidebar.
- Greeting/profile use the signed-in user; logout uses the real CSRF-protected
  allauth flow. Removed vendor login's demo credential autofill and unconnected
  social buttons. Local email-verification behavior remains as configured.
- Original sample dashboard figures are retained for matching the template.
  Footer identifies template preview data; these are not business analytics.
- Original sidebar categories and collapse controls are retained. Other modules
  route to an explicit unconnected-screen state until their implementation
  phase. The analytics and ecommerce dashboard previews have their original UI.
- Admin permission checks and read-only preview routes remain enforced.

Verification: 37 tests and 68 static-asset subtests passed, including default
login routing, legacy routing, permission boundaries, both dashboard renders,
all referenced local assets and POST logout. JavaScript syntax checks passed.
Strict production static collection passed (113 copied, 568 unmodified,
1181 post-processed outputs).
Browser visual/interaction review could not run: Computer Use returned no
browser surfaces and reported `Browser is not available: iab`. Do not claim a
pixel comparison or browser interaction test from the template/HTTP checks.

Original vendor design/license headers are retained. Backend functionality for
the future menu modules and real analytics is outside this visual integration.
