# ADR-029: Error codes for framework-level failures

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Claude Code under founder's standing approval (2026-09-30: "follow recommendations")

## Context
`05` §1.3 lists every allowed error code. The list has none for an unhandled server error (500), a wrong HTTP
method (405), an unsupported request body type (415) or an unsatisfiable `Accept` header (406). All four are
produced by Django/DRF on every API and must still use the error envelope.

## Decision
Add to the `05` §1.3 registry:

| HTTP | Code |
|---|---|
| 405 | METHOD_NOT_ALLOWED |
| 406 | NOT_ACCEPTABLE |
| 415 | UNSUPPORTED_MEDIA_TYPE |
| 500 | INTERNAL_ERROR (message is generic; never exception details) |

User-facing messages for every code are translation keys `errors.<code lowercase>` (ADR-025); the English
text is the key's source.

## Consequences
+ Every API response, including framework errors, has one shape. Additive, so v1 is unaffected.

## Alternatives considered
Map them onto existing codes (rejected: 500 as VALIDATION_ERROR misleads clients and retries).
