# K07 B DISCUSSION — Dialogue discussion and review history identities

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07B_DISCUSSION.md`, original-file SHA-256 `72dfbdd59e7156828302549a1ddff5c9341121758e723555be6398fdd90a6e51`.

Recorded batch: 2–3 October 2026.

## Change

Editor comments used kind=editor plus entry ID. Review comments/history used document ID and external unit ID. Activity joined current identities instead of sentinel/path inference. Receipts remained immutable; replay after deletion returned the old result without recreating a comment. Review history could survive absence of a current unit.

## Evidence and limits

Focused tests ran only after dependent migration, consumers and fixtures were integrated. A first UI launch failed before tests because uv was absent from PATH; a private config pointed to the existing environment without changing production dependencies. Native window rendering and the full H04 suite were outside this branch.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
