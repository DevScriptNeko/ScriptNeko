# K07 A MIGRATION — Access and role identity migration

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07A_MIGRATION.md`, original-file SHA-256 `9a0551030fbc2e0d76d25e4c2d68fc3be8d34d2911e40e0ccbe2f1bde0240614`.

Recorded batch: 2–3 October 2026.

## Change

Append-only V26 replaced access/role project_folder relations with existing project IDs. Exact BINARY catalog mapping included retired projects, preserved IDs, grants, historical grantors and sequence high-water marks, and created no identities. Read-only preflight rejected unknown schemas/extensions or ambiguous/missing mappings with bounded opaque diagnostics.

## Evidence and limits

The recorded integrator acceptance reports 43 passes: 16 ACL migration and 27 preflight scenarios. Full offline wrapper/backup/lease and runtime integration remained separate checks.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
