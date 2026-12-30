# ADR-040: Photo try-on readiness (front/back pictures, spend cap, consent, licence check, staff test mode)

- **Status:** ACCEPTED (founder, 2026-12-30: "sab complete kro" for the five listed items)
- **Date:** 2026-12-30
- **Extends:** ADR-014 (photo try-on), ADR-039 (hosted providers). Additive only: no shipped field, endpoint or
  state is removed or renamed.

## Context
The founder will run photo try-on on a paid hosted API (Gemini or OpenAI) with a small prepaid budget. Before that
the system must control cost, tell shoppers where their photo goes, refuse unlicensed models up front, and allow a
full check of the flow without spending anything.

## Decision
1. **Front, or front and back** (amended the same day, founder: "front and back … admin mein yh setting"; it
   replaces the first draft's 1–3 front variations, which would only spend money): `VtonSettings.views` =
   `FRONT` (default) or `FRONT_BACK`. With `FRONT_BACK` one job makes the front picture and then the back picture:
   - the back uses the product's own back photo (`ProductMedia.view = BACK`) with `back_prompt` when the product
     has one, else the front photo with `back_guess_prompt` (the AI shows the back itself);
   - only Gemini and OpenAI make the back; FLUX VTO, FASHN and our GPU server make the front only;
   - if the back fails the front is kept. The back is stored in `TryOnResult.extra_keys`; `GET /tryon/jobs/{id}`
     adds `result.urls` and `result.views` (`["FRONT", "BACK"]`). One try-on reserves one TRYON_PHOTO usage.
   Product photos get `ProductMedia.view` (FRONT / BACK / SIDE / UNKNOWN, staff override `view_manual`): a file name
   containing "back" is the back; otherwise, for one person, MediaPipe pose shoulder order (the person's left
   shoulder on the picture's left = seen from behind; shoulders close together = side). Checked on the imported
   catalogue (40 on-model photos): the one real back photo was the only one detected as BACK. The front picture
   never uses a back photo. `manage.py detect_media_views` backfills existing images.
2. **Spend cap:** a price per picture for each hosted API (`AiProvider.cost_per_image`,
   `VtonSettings.gemini_cost_per_image`, console-edited). A job's cost estimate is price × pictures made (front, or front and back) (GPU server:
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
- Migrations `tryon.0010` (sets starting prices for existing AiProvider rows), `tryon.0011` (views, back prompts;
  drops the unused `images_per_tryon` of the first draft) and `catalog.0010` (`ProductMedia.view`, `view_manual`).
- Prices are estimates the founder keeps current from each provider's price page; the provider's own prepaid
  balance remains the hard limit.
