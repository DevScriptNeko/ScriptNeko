# ISLAND import/status audit — 7 October 2026

Historical English summary prepared on 26 October 2026. Original `docs/v3/PROGRESS_MIGRATION_AUDIT.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `2af22dbadb25dc2ceea491035683cfc6b9e916e6321081fc5c343aae05813090`. This records its dated implementation and evidence, not current release acceptance.

Read-only stable WAL-aware copies compared original/active V2/import-source and V3 before/after cover migration. All five contained the same 43,718 unique `(file_key, unit_id)` and exact source/target values: ordered hash 41a9607c48f5299fa51860198586cff235c7240c543b7655f35e420917351538. V2 had 43,525 translated/193 untranslated; pre-repair V3 had 0 translated/43,718 untranslated. V34→V35 had not changed those values. Integrity/FKs passed.

The one-time ZIP/sync import preserved text but omitted entry_status. Source had neither edited/approved entries nor file-status rows; zero proofreading did not show lost review. Three metrics differ: 43,525 nonempty targets(99.56%), 41,566 different-from-source(95.08%), 1,959 equal(4.48%). Text/history alone proves neither proofreading nor AI execution.

The initial auditor prepared only a private-copy review plan. A subsequent explicitly executed live repair used a new plan from a fresh consistent backup, not the earlier readonly plan. Normal edit services restored 43,525 statuses in five receipts, kept IDs/text and existing history, and added status audits. V2 sources remained unchanged; historical V2 edits/accounts were not merged. See [executed outcome](PROGRESS_AND_OVERLAY_ACCEPTANCE.md).

The original retains status hashes, all table comparisons, commands and rollback boundaries. Future metadata acceptance must inspect explicit statuses as well as text; the scoped restoration tool was not a general history/account/status-merging migration. This documentation edit performed no database operation.
