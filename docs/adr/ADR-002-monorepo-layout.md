# ADR-002: Monorepo layout

- **Status:** ACCEPTED (amended by ADR-024: no `frontend/`; `ui/` holds the Node asset toolchain)
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Backend, frontend, GPU service, infra and docs must evolve together with one CI.

## Decision
Single git repo:
```
backend/  ui/  gpu_service/  spikes/  infra/  docs/  CLAUDE.md  Makefile  .github/
```
Details in `13-coding-standards.md` §1. `spikes/` is throwaway Phase 0 code, never imported.

## Consequences
+ Atomic changes to API + client types. - CI must path-filter jobs.

## Alternatives considered
Polyrepo (rejected: contract drift).
