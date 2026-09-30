# ADR-030: Local and CI object storage: moto server instead of MinIO

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
`docs/11` §3 put `minio` + `minio-init` in the local compose stack. MinIO no longer publishes its community
images: `minio/minio` and `minio/mc` are gone from Docker Hub and `quay.io/minio/mc` refuses anonymous pulls, so
the CI image job cannot start the stack. This only affects local development and CI; staging/production use the
cloud provider's object storage (ADR-008, OQ-3).

## Decision
- The compose `storage` service is `motoserver/moto` on port 9000 (S3 API, signed URLs, bucket policies,
  versioning and lifecycle configuration). The test suite already uses moto in-process.
- Buckets are created by `python manage.py init_storage` (compose `storage-init`, our own image) instead of the
  `mc` shell script. The same command can prepare any S3-compatible environment.
- ADR-008 (buckets, key layout, signed URL TTLs) is unchanged.

## Consequences
+ No external image we cannot pull; bucket setup is Python, covered by a test.
- moto keeps objects in memory: local files reset when the `storage` container restarts, and lifecycle rules are
  stored but not executed. Acceptable for development; expiry is verified against real storage in staging.

## Alternatives considered
SeaweedFS (persistent, partial bucket-policy/lifecycle support); building MinIO from source (slow CI, we own
the image).
