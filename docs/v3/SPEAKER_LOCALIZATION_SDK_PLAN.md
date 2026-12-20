# Native speaker-name localization — historical SDK proposal

This is the earlier analysis-only proposal recorded while the application used SDK 2.15.0. It is not a statement that those version numbers or pending statuses describe the current host. Consult [Public SDK](../development/PLUGIN_SDK.md), [current plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md), and actual source for current contracts. The full original is preserved in the maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Problem and intended design

Unit.speaker mixed a readable name with verified source identity. Editing a physical name would change that context after reparse and correctly fail export. Removing speakers or weakening guards for individual engines was rejected.

The then-proposed SDK 2.17 contract followed a separate SONORO context stage allocated SDK 2.16/portable 4. It proposed one speaker_ref pointing to an actual text unit in the same document; null meant no relationship. Human-readable names were not global character IDs. speaker remained literal source context; translated display names resolved target/source separately.

A shared SDK-testing/import/export relation guard would preserve keys/order/gender/references and allow name edits only through their actual name unit. Missing references retained strict identical-speaker checks; payloads could not inject arbitrary new speaker text. Canonical serialization would use exactly key, source, target, speaker, gender, order, speaker_ref, without multiple silently accepted shapes.

Each physical name would become one normal unit. Confirmed Will opcode 42 and RealLive literal 01/name/02 frames could bind prose to it; dynamic names/configuration slots/unproved metadata would not be invented as editable fields.

## Migration and acceptance gates

The proposal required explicit baseline/native-unit snapshot version 2 and a database migration, then portable format 5 after SONORO's portable 4 checkpoint. Envelopes without Unit JSON would not automatically change version. One serializer/shared export validation would explicitly migrate old packages rather than guess six/seven-field shapes.

Historical receipts, ZIPs, and completed proofs were immutable. Pending plans/exports needed new operations/current snapshots. Adding name units required versioned parser/profile variants and explicit reconciliation preserving prose IDs, history, translations, and export scope.

Acceptance required graph validation, missing/invalid references, dependent-name edits, source/target preview, database/portable migrations, canonical round-trip, ordinary-host revisions/replay/atomic refusal, and complete Will/RealLive corpora with relocations/untouched data retained. Native-name tests did not replace font/glyph/running-game acceptance or permit title-specific host exceptions.

The detailed private analysis was `.artifacts/will-old-trials-tests/speaker-localization-sdk-analysis.md`. The historical plan itself performed no implementation or public-version upgrade.
