# K07 D REALTIME — Chat, realtime and guest grants

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07D_REALTIME.md`, original-file SHA-256 `a7943c2fcec2bc2b9f8dfcb8e649016eb207db9f932de15aa7685fb7dd3dcd42`.

Recorded batch: 2–3 October 2026.

## Change

Groups used project IDs; direct messages remained global between accounts. Presence and outbox delivery checked current authorization and exact project subscription. The guest grant namespace became `guest_project_grant_v1:<project_id>`; old folder cookies were not adopted. Password/challenge work occurred outside SQLite, followed by reauthorization.

## Evidence and limits

At this handover, compile/Ruff/schema/diff checks passed; runtime acceptance still awaited V29, shared host consumers and task/publication integration. The report explicitly did not claim those pending tests had passed.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
