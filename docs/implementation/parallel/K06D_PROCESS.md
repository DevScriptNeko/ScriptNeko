# K06 D PROCESS — Durable process restart commands

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K06D_PROCESS.md`, original-file SHA-256 `a71ba1babd6e1fd22fdee276b24635d8c6290be137d8ed83374da8a112e1dcfe`.

Recorded batch: 2–3 October 2026.

## Change

The process client used installation/account scope and stored the original instance_id and operation_id. Persistence preceded each send/retry. Malformed or foreign records blocked transport; acknowledgement cleanup failure preserved the original command. Observing the completed replacement process did not send another restart.

## Evidence and limits

The record reports 25 Node, 22 Python and 10 Chromium passes on synthetic fixtures. It did not restart the private server through a real launcher.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
