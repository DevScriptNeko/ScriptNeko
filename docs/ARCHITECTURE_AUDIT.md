# Architecture audit — 10 September 2026

Historical English summary prepared on 26 October 2026. Original entry `docs/ARCHITECTURE_AUDIT.md` is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `b74ef60195d85e6de9a7b7dabfb6e3afd31b9c7fd6bfe71224c33ee744e876de`. This is a dated record, not new acceptance.

The audit recommended a primarily local application with optional team sharing, a modular monolith, Flask, host-local SQLite/files, durable local jobs and one launcher. Windows-native functions should have their own client boundary. SaaS organizations/billing and mandatory Redis/PostgreSQL/microservices were outside the immediate scope. Merely changing frameworks or splitting files would not repair authorization/data consistency.

## Findings and priorities

| IDs | Historical finding |
| --- | --- |
| A01–A06 | Unified access policy, contained storage, safe secrets/admin bootstrap/sessions, safe text rendering, separation of local-device from public server APIs, clean source releases. |
| A07 | Application factory and explicit instance-owned dependencies. |
| A08 | Optional SaaS organization isolation, outside the local-release requirement. |
| A09–A15 | One transactional dialogue writer, concurrent-edit conflicts, versioned migrations/connections, durable queue, typed configuration ownership, session revocation/HTTP protection and bounded imports. |
| A16–A23 | Realtime/cache ownership, reliable production startup/recovery, domain/service boundaries, format adapters, configurable language/game integration, public plugins, modular browser clients and versioned API/error contracts. |
| A24–A27 | Appearance contracts, separate native client, reproducible tests/dependencies/team workflow, privacy-aware diagnostics and operation history. |
| A28 | Optional commercial/organization lifecycle, not a local-release blocker. |

The proposed order was reproducible baseline/backup, security boundaries, explicit composition, transactional identities/data, reliable local operation, SDK/frontend/native contracts, then optional team acceptance. It favored bounded vertical migrations with preserved user data and tests. Existing working features were to remain.

No refactor or fix was performed merely by writing this audit. Its 22 September note directs each A01–A28 finding to [release readiness](development/RELEASE_READINESS.md); the 1 October [API re-audit](development/API_MIGRATION_AUDIT.md) identified H01–H04. See the [historical plan](implementation/PLAN.md) and [progress](implementation/PROGRESS.md) for subsequent work. Original file maps, source observations and test commands remain in the archived report; they are not assertions about current line numbers.
