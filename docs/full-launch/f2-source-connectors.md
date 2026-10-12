# F2 — Source connector factory and brand registry

Status: IMPLEMENTED IN CODE. Existing ingestion pipeline is retained and extended; no duplicate scraper pipeline is created.

## Existing implementation retained

- `MerchantSource` remains the per-brand source registry and keeps source policy, domains, schedule, credentials,
  category mappings and takedown state.
- Existing Google feed adapter, JSON-LD spiders, normalizer, idempotent `ImportRun`, dead letters, snapshots,
  rollback and Celery Beat schedules remain the execution path.
- The Rizz Sources screens remain the operator workflow.

## F2 additions

- Connector registry metadata is exposed from the existing adapter registry (`key`, kind, version and availability).
- Each source now records connector version and last verification health (`GREEN`, `AMBER`, `RED`, `UNKNOWN`) with a
  safe detail string and timestamp.
- A completed/partial/failed import updates that existing source health state; the existing Rizz source detail page
  displays it beside the connector.
- `python manage.py check_source_readiness` produces a machine-readable launch evidence report and exits non-zero
  when any registered source is blocked.

## Exit gate

1. Register every launch brand with an approved source policy and an explicit connector/feed/spider; run the readiness command.
2. Run one controlled import per launch source and reconcile fetched, normalized, dead-lettered and published counts.
3. Verify Beat schedules, conditional fetch cursors, rate limits and takedown behavior in production-like workers.
4. Any unsupported brand is marked blocked; it is never silently counted as launch coverage.
