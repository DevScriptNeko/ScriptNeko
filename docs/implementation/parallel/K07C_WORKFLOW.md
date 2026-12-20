# K07 C WORKFLOW — File workflow, groups and catalog identity

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07C_WORKFLOW.md`, original-file SHA-256 `7a1942bdff5474e75e041d7c0f3c5334b3762c8c0c2da6fa263c4906c3c0a5f2`.

Recorded batch: 2–3 October 2026.

## Change

Status and assignment referenced document IDs. Groups referenced project IDs and an ordered membership relation. New mutations explicitly registered portable file keys after authorization/receipt/CAS; reads and replay did not create identities. Historical receipts kept original bytes after document relocation. A scoped-save row-count check prevented deleting another project's members.

## Evidence and limits

The integrated focused record reports 108 Python and three Chromium passes. Scope included rollback, Unicode/case/path collisions, empty/missing documents, historical replay, workflow, catalog, statistics and queries. Full H04 and subsequent collaboration migrations remained separate.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
