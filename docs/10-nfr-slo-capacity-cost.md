# 10 — Non-Functional Requirements, SLOs, Capacity & Cost

## 1. Performance budgets (pilot)

| Metric | Target | Measured by |
|---|---|---|
| Catalog API p95 (warm cache) | < 500 ms; list < 300 ms | Prometheus histogram, k6 |
| PDP TTFB (server-rendered) p75 | < 800 ms | RUM (web-vitals) |
| LCP mobile p75 | < 2.5 s | RUM |
| Live AR startup (CTA tap → first render) | < 3 s broadband mid-tier device | telemetry `startup_ms` |
| Live tracking FPS | target 30, minimum 24 on supported devices | telemetry |
| GLB size | accessories low LOD ≤ 1.5 MB, high ≤ 3 MB | validator |
| Color switch (live) | < 300 ms | telemetry |
| VTON job p95 (queue + inference) | ≤ 20 s provisional; final from Phase 0 | job timestamps |
| Asset generation | ≤ 10 min per product (offline) | job timestamps |
| Ingestion freshness | price/stock ≤ 2× schedule interval | ImportRun |
| Availability (API) | 99.5% monthly | uptime check |

## 2. SLOs & error budgets
- API availability 99.5% / 30 d (≈3.6 h budget). Burn alerts: 2% in 1 h, 5% in 6 h.
- Try-on session success (RENDERED / STARTED excluding PERMISSION_DENIED) ≥ 85% on supported devices.
- VTON success (SUCCEEDED / created excluding user-input errors) ≥ 95%.
- Webhook processing lag p95 < 60 s.
When budget exhausted: freeze feature releases for that area until recovered.

## 3. Supported device matrix (initial, confirm in Phase 0)
iOS Safari 17+ (iPhone 12+), Android Chrome current (mid-tier 2021+, ≥4 GB RAM), desktop Chrome/Edge/Safari
current with webcam. Others: gallery/360 fallback.

## 4. Capacity planning assumptions (pilot — validate after launch)
| Item | Assumption | Implication |
|---|---|---|
| Daily active users | 1,000 | 2 api replicas (pages + API) ample |
| Peak concurrent live try-ons | 50 | CDN GLB egress ~50 × 1.5 MB per start |
| VTON jobs / day | 500 (peak 60/h) | 1 GPU worker if p50 inference ≤ 10 s; admission control above |
| Catalog size | 2,000 products, 8,000 variants | Postgres FTS fine |
| Enabled languages / countries | 5 / 50 at launch | page cache variants = path × language × currency × country; cache short (60 s) and only for anonymous views |
| Machine translation | 2,000 products × 4 extra languages ≈ 8,000 texts initial, then deltas | batched in `default` queue; cost per §5 |
| Asset generations / day | ≤ 50 | batch nightly on gpu-3d |
| Events / day | 50,000 | single table; partition at > 50 M rows |

## 5. Unit-economics model (fill in Phase 0)
```
cost_per_vton         = gpu_seconds_p50 × gpu_price_per_second  (or API price per call)
cost_per_asset        = gpu_minutes × gpu_price_per_minute + review_minutes × reviewer_rate
monthly_fixed         = hosting + db + redis + storage + cdn + monitoring + email
cost_per_paid_user    = expected_vton_per_user × cost_per_vton × (1 + color_switch_ratio × (1 - cache_hit))
                        + monthly_fixed / paid_users + gateway_fee
cost_translation      = translated_characters × provider_price_per_character   (initial load + monthly delta)
price_floor           = cost_per_paid_user / (1 - target_margin)
```
Admission control: when `estimated_queue_wait > 60 s` or `daily_gpu_spend > cap`, new VTON jobs for FREE/GUEST
return `503 FEATURE_DISABLED` with retry hint; PAID get priority. Caps are `SiteSetting` values set by Super Admin.

## 6. Graceful degradation
- Search fails → basic filters. Recommendations fail → PDP still renders.
- GPU/provider down → VTON disabled with status message; live AR unaffected.
- Source down → last-good offers shown with timestamp until stale threshold.
- Redis down → catalog served from DB (cache miss); live try-on sessions still work (reservations use DB row
  locks); rate limiting falls back to allow-with-log; Celery broker unavailable → VTON job creation returns
  503 `SERVICE_UNAVAILABLE` (retryable) instead of queuing.
