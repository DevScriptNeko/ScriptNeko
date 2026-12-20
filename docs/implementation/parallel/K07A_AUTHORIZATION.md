# K07 A AUTHORIZATION — Authorization by canonical project ID

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07A_AUTHORIZATION.md`, original-file SHA-256 `5aad45632940bf8031493a6643b839de5b10c10dad4a251f1fb795b87da46844`.

Recorded batch: 2–3 October 2026.

## Change

Authorization consumers, role resolution, eligible recipients and relevant SQL used the authoritative project ID. Exact folder resolution remained only at explicit HTML/filesystem boundaries. Project roles retained their precedence over global roles. No ambiguous ID-or-folder fallback was added.

## Evidence and limits

Focused ACL/device/guest/presence/statistics checks were recorded. A busy UI mutex returned 75 and was not accepted as a pass. Remaining folder-based resource relations were explicitly assigned to later K07 batches.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
