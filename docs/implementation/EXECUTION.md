# Historical implementation execution guide

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/EXECUTION.md`, original-file SHA-256 `cdaab1fd4a9f1e94f44b300aecc0bf36dbc5120a27e144f7686f9b1d7d33c353`.

This was the execution companion to the September [rebuild plan](PLAN.md), not an independent authorization to start work. Repository and owner instructions take precedence. The source journal is now summarized in [Progress](PROGRESS.md).

## Recorded task loop

1. Read the plan, handover, repository instructions, relevant contracts and existing changes.
2. Select a ready task whose dependencies have been integrated. Define the result, owned files, migration needs and meaningful acceptance checks.
3. Verify assumptions against the actual implementation; audit line numbers and historical status are observations rather than current guarantees.
4. Complete implementation, consumer/data migration, appropriate tests and documentation together. Keep one authoritative contract and writer.
5. Record the actual result, failures, limits, changed contracts, dependencies and next step. Mark completion only when the stated gate is satisfied.

Use isolated synthetic fixtures. Do not experiment on private databases, production servers, installed games or paid providers without the applicable authorization. Preserve user work and unresolved commands. An access denial after a lost acknowledgement does not prove that an earlier mutation failed.

Targeted verification accompanies each change; a broad integration gate follows completed batches. Browser emulation does not establish physical-device acceptance. Unavailable OS/device/provider evidence stays explicitly unverified. Historical successful tests need not be repeated for unrelated changes.

## Parallel work

Give each worker disjoint ownership and an explicit integrated base. Agree changes to shared composition, schema, transport and bootstrap files with the integrator. Report the exact dependencies and tested snapshot; code on an unintegrated branch is not integrated acceptance. Retain original evidence and intermediate failures.

The original guide included a Polish copy-and-paste agent prompt and detailed historical task IDs. They are archived rather than presented as current instructions. Current development setup and rules are in [Contributing](../../CONTRIBUTING.md) and the [developer index](../development/README.md).
