# Full-launch F0 Backlog

This is the executable order after the truth reset. Each item needs code/doc evidence before status changes. The working branch remains master because the founder requested incremental commits there.

| ID | Task | Dependency | Status |
|---|---|---|---|
| FL-F0-T01 | Record repository boundary and current git state; isolate pre-existing uncommitted work | none | DONE |
| FL-F0-T02 | Produce capability ledger with code/test evidence | T01 | DONE |
| FL-F0-T03 | Re-run backend tests in a controlled PostgreSQL/Redis environment and save result | T01 | IN PROGRESS |
| FL-F0-T04 | Resolve or document root-level legacy root/, src/ and manage.py boundary | T01 | OPEN |
| FL-F0-T05 | Founder review of launch taxonomy and pilot order | T02 | BLOCKED by ADR-021/OQ-1 |
| FL-F0-T06 | Founder review of source rights, cloud/region and email decisions | T02 | BLOCKED by OQ-3/OQ-6 |
| FL-F0-T07 | Accept content/page-builder and no-hardcoding contract | T02 | BLOCKED by proposed ADRs |
| FL-F0-T08 | Accept TryOnPreparation/GarmentLayer/runtime contract | T02 | BLOCKED by proposed ADRs/OQ-14 |
| FL-F0-T09 | Freeze F1/UI1 vertical slice and schema migration plan | T05,T07,T08 | DONE (F1 slice documented and migrated) |
| FL-F0-T10 | Update CLAUDE.md CURRENT_PHASE and phase evidence only after F0 gate | T03-T09 | PENDING |

## First implementation slice after F0

The first approved coding slice is F1/UI1 (now started):

1. SiteIdentity, ThemeVersion, versioned menus and published content pointer.
2. Rizz screens for Website Identity, Theme Studio and Navigation Builder.
3. site/config, site/navigation and site/pages/{slug}/layout APIs.
4. Contract tests, OpenAPI generation and cache/version behavior.

The live clothing engine is not the first slice because it depends on the accepted preparation, asset and runtime contracts.

F2 is now in progress: existing ingestion source/adapters are being extended in place with connector registry and
health evidence before adding any brand-specific connector.

F3 is now implemented in code on top of the existing Assets/Try-On factory; its operational gate is focused runtime
testing with real catalog media and the configured model/storage services.
