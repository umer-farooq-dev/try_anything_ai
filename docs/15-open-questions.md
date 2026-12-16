# 15 — Open Questions

Claude Code: when the docs do not answer something, add an entry here and stop work that depends on it.
Founder answers inline, then the answer is moved into the right doc/ADR and the entry marked RESOLVED.

## Template
```
### OQ-<n>: <short title>
- Raised by: Claude Code | founder     - Date: YYYY-MM-DD     - Phase/task: P?-T??
- Blocking: yes/no
- Question:
- Options considered (with trade-offs):
- Recommendation:
- Answer (founder):
- Resolved in: <doc/ADR link>     - Status: OPEN | RESOLVED
```

## Current open items

### OQ-1: Pilot category order (D-01)
- Blocking: Phase 6/8 start. Options A accessory-first / B clothing-first (ADR-021). Status: OPEN.

### OQ-2: Payment provider & legal entity country (D-06)
- Blocking: Phase 5. Worldwide sales (ADR-025). Shortlist to evaluate: merchant-of-record (e.g. Paddle,
  Lemon Squeezy), Stripe via an eligible entity, regional gateways where needed. Criteria: entity eligibility,
  countries served, recurring billing, multi-currency (USD default), tax handling, payout, webhooks, fees, refunds.
  Status: **RESOLVED 2026-10-02 — Stripe** (founder: "stripe ke setting krni hai admin mein"). Credentials (secret,
  publishable, webhook signing secret, sandbox/live mode, title, logo) are entered in the console (ADR-031), never
  in `.env`. Stripe Billing gives native recurring billing, so no ManualRenewalStrategy. Open: dual approval for
  gateway changes (docs/09 §3) is deferred while there is a single Super Admin.

### OQ-3: Cloud provider & region (ADR-022)
- Blocking: Phase 1 staging deploy. Criteria: latency to target markets (CDN for global reach), managed Postgres/Redis, GPU availability,
  cost, data-protection terms. Status: OPEN.

### OQ-4: VTON provider (self-hosted FASHN VTON v1.5 vs commercial API)
- Blocking: Phase 8. Decided by Phase 0 Spike B scores, latency, cost, licence. Status: **RESOLVED 2026-10-02 — self-hosted** on the founder's own server ("koi api ne use krni kisi ke"):
  no third-party inference API. gpu_service (ADR-015) runs VTON and image-to-3D. Open: the server's GPU (model, VRAM)
  decides which models fit; each model still needs a commercial-use licence in ModelRegistry before it runs.

### OQ-5: CAPTCHA vendor (Turnstile vs hCaptcha)
- Blocking: Phase 2 task P2-T08. Status: **RESOLVED 2026-10-01 — Cloudflare Turnstile** (founder). Keys, risk
  threshold and on/off (`guest_captcha` switch) are set in the control console (ADR-031).

### OQ-6: Transactional email provider
- Blocking: Phase 2 (verification emails in staging). Status: OPEN.

### OQ-7: First 2–3 sources and their policy evidence
- Blocking: Phase 3 production data. Development can use fixtures. Status: RESOLVED (founder, 2026-10-02).
- Decision: launch with public-website scraping of brand sites **without asking brands first** (ADR-011 "start
  with free scraping"); partnerships come later, once real user analytics exist. "Policy approval" is our own
  check, not brand consent: staff record robots.txt and terms review per source, a Super Admin approves.
- Kept rules (ADR-011): robots.txt obeyed, ≥ 2 s delay, ≤ 2 parallel requests, honest bot user agent + `/pages/bot/`
  contact page, auto-pause on 403/429 and **no bypassing blocks** (no proxy rotation, CAPTCHA solving or
  anti-bot evasion), takedown honoured within 24 h (F10). Open-source scraper code may be reused inside our
  Scrapy spiders when it follows these rules. Images are shown from the merchant (no stored copy) unless a
  source allows storing.
- First brands (founder, 2026-10-02) — testing starts with Pakistani brands; the product stays worldwide
  (ADR-025): PKR and Pakistan are added and enabled from the console, the sources ship to `LISTED [PK]`.
  Platform check on 2026-10-02 (home page + robots.txt only, our bot user agent):

  | Brand | Website | Platform seen | Spider | Notes |
  |---|---|---|---|---|
  | Khaadi | khaadi.com | Salesforce Commerce Cloud | `jsonld` (check JSON-LD on product pages) | robots allows products |
  | Sapphire | pk.sapphireonline.pk | Salesforce Commerce Cloud | `jsonld` (check) | robots blocks named scraper bots, not `*` |
  | Gul Ahmed | gulahmedshop.com | Shopify | `shopify` | |
  | Alkaram Studio | alkaramstudio.com | Shopify | `shopify` | |
  | Zellbury | zellbury.com | Shopify | `shopify` | |
  | Bonanza Satrangi | bonanzasatrangi.com | Shopify | `shopify` | |
  | Junaid Jamshed (J.) | junaidjamshed.com | Shopify | `shopify` | |
  | Outfitters | outfitters.com.pk | Shopify | `shopify` | |
  | Breakout | breakout.com.pk | Shopify | `shopify` | |
  | Diners | diners.com.pk | Shopify | `shopify` | |
  | Edenrobe | edenrobe.com | Shopify | `shopify` | |
  | Stylo | stylo.pk | Shopify | `shopify` | shoes/bags |
  | Borjan | borjan.com.pk | Shopify | `shopify` | shoes |
  | Metro Shoes | metroshoes.com.pk | — | — | site answered 402 / no response to our bot: confirm the address |

  Each is added in Import → Sources (start URL = a collection page), policy facts filled after reading its
  terms and robots.txt, then approved by a Super Admin. Category mappings (e.g. "Unstitched", "Kurta") are set per
  source; new women's/men's clothing and footwear categories are created in Catalog → Categories as needed.

### OQ-8: Retention of invoices/payment records required by tax law
- Blocking: Phase 5 deletion flow finalisation. Status: OPEN (legal).

### OQ-9: Translating catalog content (brand/category/product text)
- Answer (founder, 2026-09-30): Yes — the whole website is translated: UI, brands, categories, products,
  plans, pages and emails.
- Resolved in: ADR-026     - Status: RESOLVED

### OQ-10: Country availability of offers (worldwide)
- Answer (founder, 2026-09-30): A product that does not ship to the viewer's country is not shown there;
  the brand stays visible.
- Resolved in: ADR-027     - Status: RESOLVED

### OQ-12: Self-service data export and account deletion (P2-T09)
- Raised by: founder - Date: 2026-10-01 - Phase/task: P2-T09
- Decision for now: deferred. Users cannot export or delete their account themselves; staff set Active /
  Suspended in the control users screen. Status: OPEN — revisit before launching where privacy law requires
  self-service export/deletion (docs/09 §5).

### OQ-11: Machine-translation provider
- Raised by: Claude Code - Date: 2026-09-30 - Phase/task: P2-T16
- Blocking: automatic translation only (manual translation and the Fake provider work without it).
- Question: Which provider translates catalog/page/email text?
- Options: DeepL API (strong quality for European languages, per-character price), Google Cloud Translation
  (widest language coverage), an LLM API (good for fashion wording, needs glossary/prompt control).
  Criteria: languages needed, quality on fashion terms, price per million characters, data-retention terms (DPA).
- Recommendation: decide after the first 3–5 target languages are chosen; start with the Fake provider.
- Answer (founder, 2026-10-01): both, chosen in the console. System settings → Machine translation holds the provider (DeepL or Google Cloud Translation), its API key (encrypted, write-only, ADR-031), the on/off switch `auto_translate` and `auto_publish_machine`. Switching provider needs that provider's key. A no-network Fake provider is offered only in local/test settings.
- Status: RESOLVED

### OQ-13: PDF library for brand reports (P11-T03)
- Raised by: Claude Code - Date: 2026-10-03 - Phase/task: P11-T03
- Blocking: the PDF file only. Reports are generated and exported now as a self-contained, print-ready HTML file
  in the `exports` bucket behind a signed link; "Print → Save as PDF" in a browser gives the PDF.
- Question: may we add a server-side HTML → PDF library (not in docs/13 §9)?
- Options: WeasyPrint (BSD, pure Python + system Pango libraries in the image), a headless Chromium print via the
  Playwright already used for scraping (no new dependency, heavier), or keep HTML only.
- Recommendation: Playwright print in the worker (no new dependency) when PDF is needed.
- Status: OPEN

### OQ-14: Garment layers from brand pictures (P13-T03)
- Raised by: Claude Code - Date: 2026-10-09 - Phase/task: P13-T01/T03
- Blocking: quality of live dress try-on, not the build.
- Question: which garment segmentation / background removal models (commercial licence) give clean layers for
  Pakistani clothes (kurta, lawn suit with dupatta, shalwar) from the brands' on-model pictures?
- Options: background removal on clean product pictures; garment segmentation on on-model pictures; asking
  partner brands for flat/clean pictures.
- Recommendation: decide from the P13-T01 prototype on 5 real dresses, tested on Kaggle/Colab.
- Status: OPEN

### OQ-15: "Buy at {brand}" button on the product page
- Raised by: founder - Date: 2026-12-16 - Phase/task: website product page (docs/08)
- Blocking: nothing.
- Question: should the product page show the "Buy at {brand}" link to the brand's shop (affiliate `/r/{token}`)?
- Answer (founder, 2026-12-16): no. While there is no payment gateway and the system is not open to the public,
  no product or try-on page shows a buy button. The `/r/{token}` redirect and click tracking stay in the code so the
  button can return with one template line when the founder decides.
- Status: RESOLVED

### OQ-16: Commercial human parser for FASHN VTON 1.5 (HD photo try-on)
- Raised by: Claude Code / founder's teacher - Date: 2026-12-16 - Phase/task: ADR-038, later photo try-on
- Blocking: commercial HD photo generation only (live try-on is not affected).
- Question: which human parser can replace `fashn-human-parser` (NVIDIA SegFormer research licence) with a fully
  commercial chain (original weights, training-data terms, upstream licences, redistribution)?
- Options: SCHP-ATR-18 (to be verified end to end), other parsers with clear commercial terms. A Hugging Face
  licence tag alone is not proof.
- Decision so far (founder, 2026-12-16): do not deploy the default FASHN pipeline commercially; build an
  interchangeable human-parser interface; keep photo generation disabled until the whole chain is cleared.
- Status: OPEN
