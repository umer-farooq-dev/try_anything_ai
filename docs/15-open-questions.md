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
  Status: OPEN.

### OQ-3: Cloud provider & region (ADR-022)
- Blocking: Phase 1 staging deploy. Criteria: latency to target markets (CDN for global reach), managed Postgres/Redis, GPU availability,
  cost, data-protection terms. Status: OPEN.

### OQ-4: VTON provider (self-hosted FASHN VTON v1.5 vs commercial API)
- Blocking: Phase 8. Decided by Phase 0 Spike B scores, latency, cost, licence. Status: OPEN.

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
- Still needed: the founder's list of first brands/websites to add as sources.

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
