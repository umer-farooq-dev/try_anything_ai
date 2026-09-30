#!/bin/sh
# Creates the ADR-008 buckets with their lifecycle rules. Idempotent; run by the compose `minio-init` service.
set -eu
mc alias set store "$STORAGE_ENDPOINT_URL" "$STORAGE_ACCESS_KEY" "$STORAGE_SECRET_KEY"
P="$STORAGE_BUCKET_PREFIX"
for purpose in public-assets private-uploads private-results ingestion-raw exports; do
  mc mb --ignore-existing "store/$P-$purpose"
done
mc anonymous set download "store/$P-public-assets"
mc version enable "store/$P-public-assets"
expire() {  # bucket days
  mc ilm rule rm --all --force "store/$P-$1" >/dev/null 2>&1 || true
  mc ilm rule add --expire-days "$2" "store/$P-$1"
}
expire private-uploads 1    # D-15: user photos 24 h
expire private-results 30
expire ingestion-raw 30
expire exports 7
