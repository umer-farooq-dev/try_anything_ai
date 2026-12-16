# Phase specs

Work only on the phase in `CLAUDE.md` → CURRENT_PHASE. Task IDs `P<phase>-T<nn>` are used in branch names,
commits, and test names.

| Phase | Title | Release |
|---|---|---|
| [00](phase-00.md) | Discovery, permissions & feasibility spikes | R0 |
| [01](phase-01.md) | Engineering foundation & API contract | R0 |
| [02](phase-02.md) | Accounts, guest sessions, consent, RBAC & secure admin | R0 |
| [03](phase-03.md) | Catalog, ingestion & data quality | R1 |
| [04](phase-04.md) | Brand-first website/PWA, affiliate & legal pages | R1 |
| [05](phase-05.md) | Plans, entitlements, usage, billing & dashboard | R1 |
| [06](phase-06.md) | AI 3D Asset Factory | R1 |
| [07](phase-07.md) | Glasses live AR (3D, side view) | R1 |
| [08](phase-08.md) | Camera-guided dress photo try-on (now the optional HD photo, ADR-032) | R2 |
| [09](phase-09.md) | Watch & accessory AR | R2 |
| [10](phase-10.md) | Saved looks, recommendations & analytics | R2 |
| [11](phase-11.md) | Brand Partner Program & API migration | R2 |
| [13](phase-13.md) | Live dress try-on on the device (ADR-032) — runs before 12 | R2 |
| [14](phase-14.md) | Live 3D garment engine, Milestone 1: men's T-shirt (ADR-038) | R2 |
| [12](phase-12.md) | Production hardening & controlled launch | R3 |

Terminology after ADR-023/024: "admin", "ops" and "dashboard" for staff always mean **control console screens**
(`/control/`, Rizz); "frontend" means **Pixio templates + plain JS modules** (`08`). Every model a phase adds gets
its control screens in that phase. Never Django admin, never Next.js.

Order depends on ADR-021 (D-01): default 0→12; clothing-first runs 8 right after 5. Founder order (2026-10-09): 9 → 10 → 11 → 8 → 13 → 12.
Every phase ends with the universal gate: acceptance tests green, OpenAPI diff reviewed, security/privacy checks,
staging demo accepted, evidence in `docs/qa/phase-XX-evidence.md`, CLAUDE.md CURRENT_PHASE updated.
