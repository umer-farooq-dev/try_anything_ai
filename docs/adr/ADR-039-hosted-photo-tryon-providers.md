# ADR-039: Hosted photo try-on providers (OpenAI, FLUX VTO, FASHN) as optional console choices

- **Status:** ACCEPTED (founder, 2026-12-30: "han yh bana do")
- **Date:** 2026-12-30
- **Extends:** ADR-015 (InferenceProvider adapter), ADR-031 (console-managed encrypted credentials). Amends the
  "no third-party AI API" line of ADR-021 / OQ-4 for photo try-on only: hosted APIs are optional, off by default,
  and the platform keeps working with our own gpu_service.

## Decision
- Photo try-on (`VtonSettings.provider`) can be one of: `GPU_SERVICE`, `GEMINI`, `OPENAI` (GPT Image edits with two
  reference images), `FLUX_VTO` (Black Forest Labs virtual try-on), `FASHN` (FASHN try-on API).
- Each hosted API has one `AiProvider` row: write-only encrypted key, model id, prompt (`{garment_type}`
  placeholder), timeout and a few documented options, edited in Control console → System settings → AI providers.
- Every provider returns `(model id, "api")`; it runs only if that pair is registered and commercially cleared in
  AI model licences (unchanged licence gate).
- Shopper photos leave our servers only for the provider chosen by the founder, after the shopper's PHOTO_UPLOAD
  consent; results are stored in our private bucket and the provider's copy is not used. Result downloads are
  accepted only from the provider's own hosts.

## Consequences
- New model `tryon.AiProvider`; provider choice list extended (migration 0009).
- Cost is per image at the provider; budgets are set at the provider (prepaid where possible) plus our quotas.
- The consent text must name external processing before a hosted provider is switched on for shoppers.
