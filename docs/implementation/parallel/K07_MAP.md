# K07 MAP — Canonical identity migration map

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07_MAP.md`, original-file SHA-256 `8b07e3340cfd3864f9a2e4572dcd91998762da7d402a78c5ccf010762d7def28`.

Recorded batch: 2–3 October 2026.

## Change

The historical schema inventory mapped writers, readers, receipts, outbox/manifests, guest cookies, SDK/native boundaries and recovery before K07 migration. It distinguished historical tables from active compatibility endpoints.

## Evidence and limits

Read-only inspection of a new synthetic V25 schema covered 69 tables: 20 included project_folder, 9 project_id and 4 document_id. This was an inventory, not evidence that real data migration or backup had succeeded.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
