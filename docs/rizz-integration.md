# TryAnything AI admin using Rizz

The admin uses the supplied Rizz layout, compiled colors/typography, cards,
tables, icons, responsive sidebar, SimpleBar and light/dark switch.
Product branding, navigation and content belong to TryAnything AI.
Canonical URL: /control/. The legacy /dashboard/ and staff login reach it.

## Phase 0/1 screens available now

| Screen | URL | Data and behavior |
| --- | --- | --- |
| Dashboard | /control/ | Actual enabled-language, enabled-currency and saved-translation counts; saved defaults; working navigation |
| Languages | /control/languages/ | Saved languages, default badge, enabled state, direction and translation counts |
| Currencies | /control/currencies/ | Saved currencies, default badge, symbols, precision, position and enabled state |
| System Status | /control/status/ | Fresh dependency probes on each visit/refresh; available, unavailable and not-enabled results; existing API links |
| Activity Log | /control/activity/ | Recorded audit events, request IDs and 25-row pagination; requires audit-view permission |

Configuration pages are read-only in this phase. Editing languages/currencies,
translation publishing, exchange rates, users/roles and MFA are Phase 2.
There are no demo analytics, ecommerce pages, template component menus, fake
notifications, stock user portraits, decorative search, or future-module links.
The old /control/preview/ URLs return 404. No database records were removed.

All screens require an active staff account with
configuration.view_siteconfiguration. Activity additionally requires
configuration.view_auditevent, and its menu is hidden without that permission.
Admin responses are not cached. GET access records an audit entry; writes to
these read-only screens are rejected. Sign-out keeps the POST/CSRF flow.

## Manual checks

1. Sign in and open Dashboard; compare the saved defaults and counts with
   Languages and Currencies. English/USD are the seeded defaults, not forced
   display values. Disabled records stay visible in the admin lists.
2. Open System Status and refresh. A disabled local task broker is explicitly
   marked Not enabled. The page does not claim to execute worker tasks.
3. Open the language/currency API response from System Status and compare it
   with enabled records. Open the website using the account menu.
4. With audit permission, open Activity Log and verify your recent page visits.
5. Use the existing Rizz sidebar toggle, theme switch and Sign out.

## Source and verification

Supplied theme source remains at AdminDashboard/admindashboard/rizz.
Templates/assets are namespaced under control/. The sidebar uses the Rizz
stylesheet's 1200px breakpoint. Run npm ci --ignore-scripts and npm run build
inside ui/ to rebuild assets. Imported vendor libraries/license notices remain;
chart/map libraries are not loaded by the current workspace.

42 tests and 40 asset subtests passed after cleanup, covering live values,
removal of demo output/routes, staff/audit permissions, escaping, read-only
behavior, truthful service results, pagination, login routing and logout.
Automated HTML checks do not establish browser pixel or interaction comparison;
the previous browser connection was unavailable.
