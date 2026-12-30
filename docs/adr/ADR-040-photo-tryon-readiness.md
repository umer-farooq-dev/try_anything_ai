# ADR-040: Photo try-on readiness (pictures per try-on, spend cap, consent, licence check, staff test mode)

- **Status:** ACCEPTED (founder, 2026-12-30: "sab complete kro" for the five listed items)
- **Date:** 2026-12-30
- **Extends:** ADR-014 (photo try-on), ADR-039 (hosted providers). Additive only: no shipped field, endpoint or
  state is removed or renamed.

## Context
The founder will run photo try-on on a paid hosted API (Gemini or OpenAI) with a small prepaid budget. Before that
the system must control cost, tell shoppers where their photo goes, refuse unlicensed models up front, and allow a
full check of the flow without spending anything.

## Decision
1. **Pictures per try-on:** `VtonSettings.images_per_tryon` (1–3, default 1). One job makes that many pictures with
   the same photo and garment; pictures 2–3 are extras (if one fails, the ones made are kept). They are stored in
   `TryOnResult.extra_keys`; `GET /tryon/jobs/{id}` adds `result.urls` (all pictures, `url` first). One try-on
   reserves and commits one TRYON_PHOTO usage, however many pictures it makes. Deleting or expiring a result removes
   every picture.
2. **Spend cap:** a price per picture for each hosted API (`AiProvider.cost_per_image`,
   `VtonSettings.gemini_cost_per_image`, console-edited). A job's cost estimate is price × pictures made (GPU server:
   seconds × GPU price, unchanged). The existing daily cap (`daily_gpu_spend_cap`) now counts today's spend plus the
   jobs still queued or running plus the new one.
3. **Consent:** when the chosen provider is an outside service (Gemini, OpenAI, FLUX VTO, FASHN) the photo page
   names the company and the shopper must tick "I agree that my photo is sent to {company}" before the camera starts,
   on top of the PHOTO_UPLOAD consent.
4. **Licence check up front:** photo try-on cannot be switched on with a hosted provider unless `(model id, "api")`
   is the active, commercially cleared VTON entry in AI model licences. The settings and AI providers pages show the
   licence state. The run-time licence gate is unchanged.
5. **Staff test mode:** `VtonSettings.test_mode`. While on, signed-in staff accounts (only) can use photo try-on even
   when it is off for shoppers; their jobs call no AI service (`TestModeProvider`: the staff member's photo with the
   garment in a corner and a red TEST band), reserve no usage, skip admission control and cost 0. Shoppers are
   never affected.

## Consequences
- Migration `tryon.0010` (five additive fields; sets starting prices for existing AiProvider rows).
- Prices are estimates the founder keeps current from each provider's price page; the provider's own prepaid
  balance remains the hard limit.
