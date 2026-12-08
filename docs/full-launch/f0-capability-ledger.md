# Full-launch F0 Capability Ledger

Legend: **EXISTS** = code and focused tests found; **PARTIAL** = useful implementation but does not meet the v3.1 launch contract; **MISSING** = no implementation found; **UNVERIFIED** = evidence not run or not sufficient; **BLOCKED** = requires a founder/legal/infrastructure decision.

| Capability | Status | Evidence found | F0 disposition |
|---|---|---|---|
| Django modular backend | EXISTS | backend/config, 16 domain apps, migrations and service/selector layering | Keep as executable source |
| Root repository boundary | PARTIAL | root manage.py points to root.settings; Makefile runs backend/ | Resolve canonical commands and archive/label legacy tree |
| Custom Rizz admin | EXISTS | apps/control, templates/control, /control/, ADR-023, role/MFA tests | Extend; do not add Django admin |
| Django admin prohibition | EXISTS | django.contrib.admin absent; test asserts absence; URL comment and 404 contract | Keep as invariant |
| Storefront technical shell | EXISTS | apps/website, templates/storefront and website tests | Recompose into original v3.1 storefront; do not use FrontendWebsite as final visual template |
| Global localization | EXISTS | localization models/services, translation tests, ADR-025/026 | Reuse for page sections and identity |
| Country availability | EXISTS | catalog selectors and shipping tests, ADR-027 | Keep server-side filtering |
| Catalog brands/categories/products | EXISTS | catalog models, selectors, API and console tests | Extend with readiness and page references |
| Allowed source ingestion | EXISTS | Scrapy/feed adapters, source policy, schedules, rollback and tests | Keep; audit launch source rights separately |
| Daily scheduling | EXISTS | Celery Beat/database scheduler and ingestion schedule tests | Verify production Beat evidence |
| Product media classification | EXISTS | ingestion media classifier and tests | Feed preparation orchestration |
| Product/try-on publication separation | PARTIAL | asset publication and product mode behavior exist | Add explicit preparation/readiness contract |
| TryOnKindProfile | PARTIAL | assets.KindProfile exists | Rename/extend only through accepted ADR |
| TryOnPreparation | MISSING | no TryOnPreparation model/service/queue found | Draft contract; implement after approval |
| GarmentLayer lifecycle | MISSING | no GarmentLayer model or review workflow | Draft contract; replace prototype path |
| Clothing body segmentation | MISSING | pose landmarks exist; no live garment body mask/composer | Required for professional gate |
| Clothing mesh/depth/occlusion | PARTIAL | affine piece placement in garment.js | Prototype only; block public launch |
| Glasses 3D asset factory | EXISTS/PARTIAL | asset factory, GLB validation, model registry and reviews exist | Run real device visual gate |
| Live runtime core | PARTIAL | face/hand/pose worker, Three.js, sessions and config exist | Refactor plugin interface and capability tiers |
| Camera privacy | EXISTS | server API excludes frames/landmarks; focused tests exist | Add network interception evidence to gate |
| Product variant switching | PARTIAL | prototype swaps layer; server/API coverage exists | Test per category and published manifest |
| Video asset library | MISSING | no VideoAsset model/control/media manifest found | Implement in UI2 after contract approval |
| Site identity | PARTIAL | limited settings/template defaults; no typed identity record | Implement SiteIdentity |
| Theme versioning | MISSING | template/static values remain | Implement safe ThemeVersion |
| Page builder | MISSING | narrow homepage_config only | Implement schema-validated PageSection |
| Navigation builder | MISSING | navigation is code-defined | Implement versioned menus |
| Preview/publish/rollback | PARTIAL | content pages have publishing; homepage lacks versioned layout workflow | Unify through site-content contract |
| SEO/social controls | PARTIAL | robots/sitemap/meta exist; no complete console profile | Implement SEOProfile |
| Mobile System APIs | MISSING | no app-policy/device/push/sync/deep-link group in OpenAPI | Draft contract; web first, Flutter later |
| Flutter code | NOT IN SCOPE | CLAUDE.md forbids mobile code in current repository | Contract only before website gate |
| Professional website design | MISSING/PARTIAL | current homepage is a simplified inherited shell; final original design is not implemented | Implement UI0-UI4 from ADR-037 |
| Production/staging evidence | UNVERIFIED | phase evidence exists, current full run timed out | Re-run in controlled environment |
| Cloud provider/region | BLOCKED | OQ-3 OPEN | Founder decision required before staging gate |
| Email provider | BLOCKED | OQ-6 OPEN | Founder decision required before production |
| Garment segmentation model/licence | BLOCKED | OQ-14 OPEN | Spike and commercial licence evidence required |
| Pilot category order | BLOCKED | ADR-021/OQ-1 OPEN | Founder acceptance required before category campaign |

## F0 evidence commands

    cd backend
    .venv\Scripts\pytest.exe --collect-only -q
    .venv\Scripts\pytest.exe -q
    cd ..
    rg -n "^  /api/v1/" docs/openapi.yaml
    rg -n "django.contrib.admin|TryOnPreparation|GarmentLayer|VideoAsset|SiteIdentity|ThemeVersion|PageLayout" backend docs

The full test command must not be marked PASS unless it exits successfully and the result is saved under docs/qa/.
