# Compatibility-remainder audit — 2026-10-01

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Update 2026-10-03: **K00–K07, H04 and E11.3 closed**; full host evidence exists, physical-device acceptance remains separate. Initial findings below are historical. Current references: [DATA_MODEL](DATA_MODEL.md), [H04](H04_RESULTS.md), [progress](../implementation/PROGRESS.md). Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Starting point and method

Base d86b2d0 after plugin API 2. Removing old endpoints had not removed duplicate data representations, old-format runtime reads or folder identity. Owner policy: no external users yet, one current contract. Move producers/consumers/schemas/examples/docs together; old data needs explicit resumable migration preserving translations/history/accounts/settings/drafts, not indefinite read-time guessing.883 allowlisted files; 445 active source/schema/theme/example files inspected: 283 Python, 48JS, 39HTML, 67JSON, 8CSS. Search included compatibility markers, aliases, nested defaults, old fields and callers; not an exhaustive every-line review or pentest.

## Findings and closure map

| ID | Original issue | Recorded resolution |
|---|---|---|
| K00 | Stale current maps/readiness declarations | Corrected onboarding/map and separated historical evidence |
| K01 | Plugin configuration/settings versions and dual legacy fields | [Configuration schema 2](CONFIGURATION_SCHEMA.md), single PLUGINS settings owner, explicit one-time migration, no runtime legacy_key |
| K02 | Duplicate project recipe selection/storage/definitions | [V21 assignment](PROJECT_RECIPE_ASSIGNMENTS.md), [V3 store](RECIPE_STORAGE_MIGRATION.md), [definition 2/V22](RECIPE_DEFINITION_MIGRATION.md) |
| K03 | Native/Luna folder-based project identity | [Local Device API 2](LOCAL_DEVICE_SDK.md), project_id/token 2 and all device clients migrated |
| K04 | Implicit/inconsistent installation-directory selection | [Shared data-directory boundary](DATA_DIRECTORY.md), explicit CLI/factory/tools |
| K05 | Normal reads repeatedly adopting historical state | Queue V23, context/glossary V24, avatars V25 one-time adoption; journals/conflict evidence retained |
| K06 | Browser drafts/commands lack stable owner identity | Versioned installation/account/project ownership; explicit recovery; wizard/review/editor/notes and persisted commands migrated across K06a–d |
| K07 | Internal relations still use folders/mixed identity | [Project relation migrations](PROJECT_ID_RELATIONS.md), canonical project/document IDs; H04 combined acceptance |

K05a–c closed 2026-10-01; K06a/b2026-10-01, c/d2026-10-02. K00–K07 completion was followed by H04, not a substitute for it; closure requires removing replaced read/write paths after migration, not merely adding new ones.

## Boundaries not to delete mechanically

Data preservation/import/migrations remain legitimate. Project folders are still filesystem locations; the defect was using them instead of identity. Existing-font fallback, missing-theme diagnostics, alternative JSON recipe fields, no-match Luna original text and explicit EN→PL presets are product features, not competing APIs. Different event types may genuinely have distinct group_id/id fields; an or/get expression alone does not prove legacy compatibility. Physical devices and publication conditions remain separate.
