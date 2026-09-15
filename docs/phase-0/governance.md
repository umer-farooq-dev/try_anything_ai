# Rights, payment and software evidence

## Merchant record (repeat for each of 2-3 candidates)

Status: PENDING. Merchant/legal owner, source endpoint and contact: pending.
Record agreement reference and private evidence location (no credentials in Git),
reviewer/date, territories, expiry, permitted catalog fields, refresh frequency,
rate limits, image caching, logo display, affiliate deep links, attribution,
image transformation and derived 3D rights separately. Record takedown contact,
revocation process and allowed destination domains. An unchecked right is not
permission. robots.txt is not a media license. No source is approved yet.

Reconcile 30-50 permitted sample products: source SKU/variant, title, dimensions,
color, sizes, decimal price/currency, stock, checked_at, destination and media
rights. Compare source and normalized values; record discrepancy and reviewer.
No sample feed has been supplied; import reconciliation remains pending.

## Gateway eligibility record

Business country/entity, beneficial owner verification, supported settlement
currency, receiving bank, recurring payment support, refund/dispute process,
provider fees, tax responsibility and sandbox/live approval: all PENDING.
Record official reference, date and provider confirmation. Do not store account
secrets or identity documents here. Integration starts after route is selected;
sandbox lifecycle and reconciliation are required in Phase 5.

On 2026-09-15 Pakistan was absent from Stripe's supported business-country list
and PayPal's REST country list. Country listing alone does not guarantee merchant
subscription eligibility. Verify the actual legal entity with the chosen provider.
Sources: https://stripe.com/global and
https://developer.paypal.com/api/codes/country-region
Subscription reference: https://developer.paypal.com/subscriptions/about

## Component/model record

For each: package/version, source, code license, weight license, transitive
components, checksum, commercial/territory limits, review date, reviewer and
approved usage. npm lock records exact library dependencies for the lab.
Three.js and MediaPipe library license files are available in installed packages.
Face model is supplied locally by tester; its checksum appears in exported report.
Production weight approval is PENDING. No VTON or image-to-3D model is selected.
All future selections must satisfy the user's free/open-source requirement;
hosting/GPU capacity and payment transaction fees remain separate costs.
