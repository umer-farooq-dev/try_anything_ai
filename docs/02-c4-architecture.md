# 02 — C4 Architecture

Diagrams are Mermaid. Level 1 = System Context, Level 2 = Containers, Level 3 = Components.

## Level 1 — System context

```mermaid
flowchart LR
  shopper([Shopper / Guest])
  staff([Staff: Product Admin, Asset Reviewer,<br/>Support, Billing Operator, Partner Manager, Super Admin])
  brand([Brand partner])
  TA[[TryAnything AI Platform]]
  sites[(Brand websites<br/>allowed scrape targets)]
  feeds[(Affiliate networks /<br/>Brand & Partner APIs)]
  pay[(Payment provider<br/>D-06)]
  google[(Google OIDC)]
  email[(Transactional email provider)]
  gpuapi[(Commercial VTON / 3D API<br/>optional)]

  shopper -- browse, try-on, subscribe --> TA
  shopper -- buy via affiliate redirect --> sites
  staff -- control console: configure, review, ops --> TA
  brand -- receives aggregate reports --> TA
  TA -- scheduled polite crawl --> sites
  TA -- feeds / APIs --> feeds
  TA -- checkout, webhooks --> pay
  TA -- sign-in --> google
  TA -- verification, receipts --> email
  TA -- inference jobs --> gpuapi
```

## Level 2 — Containers

```mermaid
flowchart TB
  subgraph Client["User device (browser)"]
    web["Website/PWA<br/>server-rendered original TryAnything AI pages + JS modules"]
    engine["Try-on engine (plain JS)<br/>MediaPipe in Web Worker + Three.js"]
    web --- engine
  end

  subgraph Edge
    cdn["CDN + WAF + TLS"]
  end

  subgraph App["Application tier"]
    api["api: Django + DRF (gunicorn)<br/>website pages, /api/v1, /r/{token},<br/>/accounts, /control"]
    beat["beat: Celery Beat (1 replica)"]
    wdef["worker-default<br/>queues: default, notifications, billing, analytics"]
    wing["worker-ingestion<br/>queue: ingestion (Scrapy)"]
    wast["worker-assets<br/>queue: assets"]
    wgpu["worker-gpu-dispatch<br/>queues: gpu-vton, gpu-3d"]
  end

  subgraph GPU["GPU tier"]
    gsvc["gpu-service (FastAPI)<br/>/v1/vton, /v1/image-to-3d, /v1/bg-remove"]
  end

  subgraph Data
    pg[("PostgreSQL")]
    redis[("Redis<br/>broker, cache, locks, rate limits")]
    s3[("Object storage<br/>public-assets, private-uploads,<br/>private-results, ingestion-raw, exports")]
  end

  web -->|HTTPS pages + JSON, cookies| cdn --> api
  engine -->|GET GLB/config via CDN| cdn --> s3
  web -->|direct PUT via signed URL| s3
  api --> pg
  api --> redis
  api --> s3
  beat --> redis
  wdef --> pg & redis & s3
  wing --> pg & redis & s3
  wast --> pg & redis & s3
  wgpu --> pg & redis & s3
  wgpu -->|HTTP, signed URLs| gsvc
  gsvc -->|read/write via signed URLs| s3
```

Rules:
- Only `api` and workers talk to PostgreSQL. `gpu-service` is stateless and has **no DB access**; it receives
  signed input URLs and signed output upload URLs.
- Browsers never talk to `gpu-service`, Redis or PostgreSQL.
- `beat` runs exactly one replica.

## Level 3 — Components inside `api` (Django)

```mermaid
flowchart LR
  subgraph api["Django project"]
    core["core<br/>ids, errors, pagination,<br/>idempotency, audit, flags"]
    acc["accounts<br/>users, guests, consent"]
    cat["catalog<br/>brands, products, search"]
    ing["ingestion<br/>sources, spiders, normalizers"]
    ast["assets<br/>factory, versions, QA"]
    sub["subscriptions<br/>plans, entitlements, usage"]
    bil["billing<br/>adapters, webhooks, invoices"]
    try["tryon<br/>sessions, VTON jobs, results"]
    aff["affiliate<br/>redirects, clicks"]
    eng["engagement<br/>favorites, looks, recs"]
    ana["analytics<br/>events"]
    ptn["partners<br/>agreements, reports"]
    loc["localization<br/>languages, currencies,<br/>translations"]
    web2["website<br/>public pages"]
    ctl["control<br/>staff console"]
  end
  ing --> cat
  ast --> cat
  try --> cat & sub & acc
  bil --> sub & acc
  eng --> cat & sub
  aff --> cat
  ptn --> cat & ana & ing & ast
  web2 --> cat & acc & sub & eng & loc
  ctl --> cat & ing & ast & sub & bil & acc & try & ptn & loc
```

## Level 3 — Try-on engine (browser)

```mermaid
flowchart LR
  cam["Camera (getUserMedia)"] --> frame["Frame pump<br/>requestVideoFrameCallback"]
  frame -->|ImageBitmap transfer| worker["Web Worker<br/>FaceLandmarker / HandLandmarker / PoseLandmarker"]
  worker -->|landmarks + matrix| solver["Category plugin<br/>computeTransform() + One-Euro smoothing"]
  solver --> scene["Three.js scene<br/>GLB + occluder + env light"]
  scene --> canvas["Canvas overlay"]
  cfg["GET tryon-config"] --> scene
  solver --> tel["Telemetry (FPS, confidence)<br/>POST events/batch — no images"]
```

## Deployment topology (pilot)

| Container | Replicas (pilot) | Scales on |
|---|---|---|
| api (serves website pages, API and control console) | 2 | CPU / p95 latency |
| beat | 1 (fixed) | — |
| worker-default | 1–2 | queue depth |
| worker-ingestion | 1 | queue depth (concurrency limited by source) |
| worker-assets | 1 | queue depth |
| worker-gpu-dispatch | 1 | queue depth (I/O bound) |
| gpu-service | 0–N (on-demand) | gpu-vton / gpu-3d backlog |
