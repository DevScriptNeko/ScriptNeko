# Architecture rebuild: historical plan

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/PLAN.md`, original-file SHA-256 `08201d1772d6206f261b5db8fb1fd121fe92c4237b371990f9cbcbbab50c68cf`.

Plan version 1 was dated 10 September 2026. It proposed one modular monolith: Flask, host-local SQLite, local files, durable local jobs and one launcher, with an optional Windows native client. SaaS billing, Redis, mandatory brokers, PostgreSQL, microservices and independent offline-installation synchronization were outside its scope.

## Work breakdown

| Stage | Intended result |
| --- | --- |
| E00 | Reproducible baseline, source allowlist, dependency locks and contributor workflow. |
| E01 | Shared authorization, validation and data boundaries. |
| E02 | Instance-owned application composition and lifecycle. |
| E03 | Canonical data ownership, explicit migrations and public services. |
| E04 | One conditional dialogue writer, revisions, receipts and recoverable drafts. |
| E05 | Versioned formats, recipes, locale pairs and file artifacts. |
| E06 | Durable local translation jobs, bounded retries, uncertainty and event delivery. |
| E07 | Public plugin SDK and tested examples. |
| E08 | Versioned HTTP APIs and modular browser clients. |
| E09 | Appearance contracts and an independent Windows client. |
| E10 | Local installation, optional team access, backup and recovery. |
| E11 | Feature acceptance, debt removal, documentation and handover. |

The owner's 23 September direction was to migrate actual consumers to current contracts and remove superseded endpoints/aliases after verification. API version 1 was not obsolete merely because of its number. Data preservation and tested migrations remained mandatory.

The 1 October priorities were: functional import/translation/edit/export/plugin flows and data safety; fresh Windows/Linux recovery; physical mobile/native/game/DPI checks; realistic scale/team access; then remaining accessibility, regression, documentation and licensing work. Focus or cosmetic work could wait unless it blocked a real operation.

## Invariants and handover

Changes were split into bounded tasks with explicit dependencies and acceptance evidence. Authorization precedes access to current data; identity is independent of folder labels; writes use a single owner and durable operation identity; retries do not fabricate success. Historical observations do not retarget deleted resources. Test fixtures use synthetic data and own their processes and ports.

The original detailed task matrix, endpoint migration inventory and audit mappings remain in the archive. For the historical outcome see [Progress](PROGRESS.md); for current contracts start at the [developer index](../development/README.md) and [SDK](../development/PLUGIN_SDK.md).
