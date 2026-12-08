# ADR-036: Evidence-based full-launch gate

- **Status:** PROPOSED (F0; founder approval required)
- **Date:** 2026-10-12
- **Deciders:** Founder review pending

## Context

Existing phase documents contain useful tests and evidence, but the repository has a mismatch between
phase labels, implementation maturity and the professional full-launch promise. A public partial launch
would hide missing category, source-rights, asset, privacy and production evidence.

## Proposal

Create one evidence ledger for every capability with separate code, automated-test, visual, staging and
production states. The full launch is NO-GO when a declared category lacks an approved asset bundle, a
source lacks rights/policy evidence, the real-device matrix is incomplete, privacy interception fails,
the content/API contract is incompatible, or production recovery/security gates are missing.

## Consequences

Internal engineering phases may proceed, but public exposure remains behind staff flags until all launch
signatures and evidence links exist. A timeout or missing result is UNVERIFIED, never PASS.
