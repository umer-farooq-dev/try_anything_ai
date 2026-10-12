# 08 — Frontend Architecture (original TryAnything AI website + Rizz control console)

Decisions: ADR-023 (control console), ADR-024 (technical Django website), ADR-037 (original public design), ADR-025 (languages/currencies), ADR-026 (whole-site
translation), ADR-027 (country availability).

## 1. Principles
- Pages are server-rendered by Django. Website views (`apps/website`) and control views (`apps/control`) are
  thin: resolve language/currency → call selectors/services → render template. No ORM writes in views.
- The public website is an original TryAnything AI design. `FrontendWebsite/` is not used as the final public
  visual template. Its historical structure may be inspected, but public components, styling, imagery and
  compositions are authored for TryAnything AI. `AdminDashboard/` remains the Rizz foundation for `/control/`.
  Never ship either folder's demo pages, demo data, cart/checkout/order pages or placeholder widgets.
- Interactive parts are plain JavaScript ES modules calling `/api/v1` (same origin, session cookie,
  `X-CSRFToken`). JSDoc types on every exported function. No React/Next.js/TypeScript/client router.
- The frontend **displays** entitlements; it never decides them. Buttons may be disabled for UX, but every action
  handles 403/429 from the server.
- All UI strings via the translation tag `{% t "namespace.key" name=value %}` (ADR-025); JS gets the strings it
  needs from a `<script type="application/json" id="i18n">` block rendered by the page. `<html lang dir>` from
  the active language. CSS logical properties for new CSS.
- Catalog/page/email text via selectors that return the translated value with fallback (ADR-026); templates
  never contain user-visible literal text.
- Money via the `{% money %}` tag / `formatMoney()` helper: original currency first; approximate converted price
  only when a fresh rate exists (ADR-025).
- Accessibility: WCAG 2.2 AA; camera UI fully operable by keyboard; guidance text also as `aria-live`.

## 2. Folder structure
```
backend/
  templates/
    storefront/                 # original TryAnything AI storefront
      base.html, partials/ (header, footer, lang-currency switcher, product-card, filters, consent-sheet ...)
      pages/ home, brands, brand, listing, pdp, try, search, pricing, content-page, redirect-error, not-available
      account/ dashboard, plan, usage, history, looks, favorites, billing, billing-return, profile, security, privacy
      account/auth/             # allauth templates restyled (login, signup, verify, reset, mfa, reauth)
    control/                    # Rizz
      base.html, partials/ (sidebar, topbar, table, form, pagination, confirm-reauth)
      pages/<module>/...        # one folder per module (see §7)
    errors/ 403.html 404.html 500.html
  static/
    storefront/                 # TryAnything AI CSS/assets + approved vendor/runtime files
      js/
        api.js                  # fetch wrapper: credentials, CSRF, error envelope → ApiError{code,...}
        i18n.js, money.js       # t(key, params), formatMoney(money, locale)
        subject.js              # ensureGuestSession()
        consent.js, favorites.js, looks.js, listing.js (cursor "load more" of HTML fragments), analytics.js
        tryon/                  # see §5
      vendor/                   # pinned copies produced by ui/ build: three, @mediapipe/tasks-vision, model-viewer
    control/                    # Rizz css/js/images + our css; htmx
ui/                             # Node toolchain only: package.json, SCSS build for approved site/Rizz assets, vendor copy, vitest, eslint
```

## 3. Page contracts (website)
| Page (URL) | Data (selectors) | Key behaviour |
|---|---|---|
| Home `/` | published site layout + catalog selectors | Admin-ordered hero/video, brands, categories, live demo, stories, product rails and trust sections; cached by content version, language and currency |
| Brands A–Z `/brands/` | brand list | Letter index, search, tier filter |
| Brand `/brands/<brand>/` | brand + BrandCategory counts, new arrivals | Category chips with counts; "New arrivals" first |
| Brand category `/brands/<brand>/<category-path>/` (`?view=new`) | product_list | Filters in URL query; "load more" by cursor (HTML fragment); try-on badge per card |
| Category `/c/<category-path>/` | product_list | Cross-brand listing, same filters |
| PDP `/p/<slug>/` | product detail | Gallery; **color swatches switch gallery + variant** (JS, no reload); sizes; price + "checked at" + notice; Try On CTA by mode; Buy → redirect_url (new tab, `rel="sponsored noopener"`); affiliate disclosure line |
| Try `/p/<slug>/try/` | tryon-config, sessions / uploads, jobs (API) | Live mirror or photo flow by mode |
| Search `/search/` | product_list(q) + suggest API | |
| Pricing `/pricing/` | plans selector | Plan cards from DB only, prices in each PlanPrice currency |
| Account `/account/...` | `/me/*` selectors | Dashboard modules per blueprint §16 |
| Content pages `/pages/<slug>/`, `/bot/`, `/redirect-error/` | ContentPage (translated) | Legal, info and bot pages edited in the control console |
URLs above are for the default language; every other enabled language uses the same path under `/<lang>/`
(e.g. `/fr/p/<slug>/`) with `hreflang` alternates (ADR-026).

Header on every page: language, currency and country switchers (enabled values only); choice stored on the
user or in `ta_lang`/`ta_currency`/`ta_country` cookies. Unknown country → dismissible "choose your country"
banner. All product grids, search and strips show only products available in the viewer country; an
unavailable PDP renders `not-available` with HTTP 404 (ADR-027). Brand pages always render.

Camera never opens on PDP load. It opens only after the user taps **Try On** and accepts the consent sheet.

## 4. Try-on mode routing
`tryon.mode` from PDP decides CTA and route:
- LIVE_3D / LIVE_2D → `/p/<slug>/try/` live mirror (LIVE_2D = clothes with a published garment layer, ADR-032).
- PHOTO_GENERATIVE → photo flow (hidden unless `vton_enabled`); for clothes it is the "Make an HD photo" button under the live view.
- VIEWER_360 → inline `<model-viewer>` on PDP (no camera).
- NONE/SIZE_ONLY → no CTA.
Unsupported device (no WebGL2, no camera, low memory) → fallback: VIEWER_360 if asset exists, else gallery.

## 5. Try-on engine (`static/storefront/js/tryon/`, plain ES modules)
```
tryon/
  core/
    camera.js            # getUserMedia (facingMode user/environment), resolution ladder 1280→960→640
    framePump.js         # requestVideoFrameCallback; createImageBitmap; transfer to worker
    workerBridge.js      # postMessage protocol (message shapes documented with JSDoc typedefs)
    capability.js        # WebGL2, OffscreenCanvas, deviceMemory, hardwareConcurrency → tier LOW/MID/HIGH
    smoothing.js         # One-Euro filter (position, quaternion slerp, scale)
    telemetry.js         # fps, confidence, startup ms → analytics queue
  workers/
    vision.worker.js     # module worker; loads FaceLandmarker|HandLandmarker|PoseLandmarker (GPU delegate w/ CPU fallback)
  render/
    scene.js             # Three.js renderer, camera matched to video FOV, env lighting (RoomEnvironment)
    glbCache.js          # GLTFLoader + MeshoptDecoder (+DRACOLoader); cache by asset_version
    occluders.js         # HEAD_V1 (canonical face/head mesh, colorWrite=false), HAND_V1
    materials.js         # applyMaterialOverrides(variant) — ADR-018
  plugins/
    types.js             # JSDoc typedef of the plugin contract (below)
    glasses.js, earrings.js (Phase 9), watch.js (Phase 9), garment.js (Phase 13: body tracker + mesh warp)
  guidance/
    faceGuide.js, handGuide.js, bodyGuide.js   # rules → translation keys
  ui/
    liveMirror.js, photoTryOn.js, guidanceOverlay.js, swatchBar.js,
    permissionGate.js, fallback.js, qualityHint.js      # enhance markup rendered by templates/storefront/pages/try.html
```

### 5.1 Plugin contract (JSDoc)
```js
/**
 * @typedef {Object} TryOnCategoryPlugin
 * @property {'GLASSES'|'SUNGLASSES'|'EARRINGS'|'WATCH'|'BRACELET'|'TOP'|'BOTTOM'|'FULL_BODY'} kind
 * @property {'face'|'hand'|'body'} tracker
 * @property {'HEAD_V1'|'HAND_V1'|'NONE'} occluder
 * @property {'user'|'environment'} facingMode
 * @property {GuidanceRule[]} guidance                     // e.g. face centered, distance, light
 * @property {(input: TrackerResult, cal: Calibration) => Transform|null} computeTransform  // null = hide
 * @property {number} minConfidence
 * @property {{lowBytes: number, highBytes: number}} assetBudget
 */
```
Glasses transform: use `facialTransformationMatrixes[0]` (head pose, metric units) as parent; place GLB at
calibration anchor (nose bridge) with `offset_m`, `rotation_deg`; scale = `real_width_mm/1000 * scale_factor`
(model authored in metres, origin at bridge). Head occluder parented to the same matrix.

Garment transform (ADR-032): PoseLandmarker points (shoulders, elbows, hips, knees) drive a mesh warp of the
garment layer's anchor points; a person segmentation mask draws arms/hands in front; the layer fades when the
body turns past the console fade angle.

### 5.2 Guidance rules (`bodyGuide.js`: HD photo capture; the live dress view uses the same rules continuously)
All must hold for 1.5 s continuous before countdown: nose, both shoulders, both hips, both ankles visible with
visibility > 0.6; body height between 60% and 90% of frame; shoulders roughly level (|Δy| < 5% frame);
wrists at least 8% frame width away from hips. Message keys: `guide.step_back`, `guide.come_closer`,
`guide.full_body`, `guide.arms_apart`, `guide.stand_straight`, `guide.hold_still`. Countdown 3 s, then capture
at max camera resolution ≤ 1920 px long side, JPEG q=0.9, mirrored → unmirrored.

### 5.3 Performance rules
- Detection in worker; render loop on main thread; if FPS < 24 for 3 s → drop video resolution one step; if still
  low → switch to LOW LOD; if still low → show "device not fully supported" and keep running.
- Preload GLB + model when Try On CTA becomes visible (IntersectionObserver), not on page load.
- Try-on modules and vendor libraries load only on the try page / when the CTA is visible, never on other pages.

## 6. State & data fetching
Server state lives in rendered HTML; JS modules fetch `/api/v1` with `api.js` and keep local state in module
scope. No global store library.

## 7. Control console (Rizz) — ADR-023
- URL scheme: `/control/` dashboard, then `/control/<module>/` list, `/control/<module>/new/`,
  `/control/<module>/<public_id>/` detail/edit, `/control/<module>/<public_id>/<action>/` POST actions.
- Modules (built in the phase that owns the models): users & sessions, roles (read-only matrix), languages,
  UI translations, currencies & rates, countries, site settings & switches, audit log, system status
  (Phase 1–2); content pages, email templates, translation review queue (Phase 2/3);
  brands, categories, products (each with a per-language translation tab), sources & policies incl. content
  language and shipping countries, import runs, dead letters, source health (Phase 3);
  homepage merchandising, affiliate clicks (Phase 4); plans, prices, overrides, subscriptions, invoices,
  refunds, gateways (Phase 5); assets, review queue `/control/assets/review/`, model registry (Phase 6);
  device QA (Phase 7); VTON jobs & GPU queue — metadata only, never images (Phase 8); partners, reports (Phase 11).
- Lists: server-side filter/sort/cursor pagination, role-scoped columns. Forms: Django forms rendered with Rizz
  markup; validation errors inline; destructive and sensitive actions use a confirm step and re-auth when
  listed in `09` §3. HTMX for partial updates; `<model-viewer>` for 3D preview.
- Sidebar shows only modules the user's role can access; every view also enforces the permission.
