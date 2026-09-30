# ADR-008: Object storage buckets, CDN and signed URLs

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Public product media/GLBs need CDN; user photos/results must be private and short-lived.

## Decision
Buckets (names prefixed by env):
| Bucket | Access | Content | Lifecycle |
|---|---|---|---|
| `public-assets` | public via CDN | approved product media copies, published GLBs, thumbnails | none |
| `private-uploads` | signed URL only | VTON user photos | delete 24h (D-15) + app delete |
| `private-results` | signed URL only | VTON results | delete 30 days + app delete |
| `ingestion-raw` | private | raw HTML/JSON snapshots, draft GLBs | 30 days |
| `exports` | signed URL only | data exports, brand reports | 7 days |
- Signed GET TTL 5 min; signed PUT TTL 10 min, content-type and max size bound.
- Object keys never contain emails or names: `{env}/{bucket-purpose}/{yyyy}/{mm}/{public_id}.{ext}`.

## Consequences
+ Clear privacy boundaries.

## Alternatives considered
Single bucket with ACLs (rejected: error-prone).
