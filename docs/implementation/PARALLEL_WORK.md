# K06 d/K07 parallel integration: historical summary

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/PARALLEL_WORK.md`, original-file SHA-256 `861fd0018eeb09532c619dfc0b5fa68883b44fff4281a26e9db0c80f5c400eb4`.

The 2–3 October 2026 batches used managed worktrees and explicit integration bases. Workers owned separate editor, settings, queue and migration scopes; the integrator owned shared composition, fixtures and final acceptance. A worktree's code was delivered before dependent runtime verification. No branch's successful checks alone completed the shared gate.

## Batch sequence

K06 d consolidated scoped browser commands for editing, chat, settings, diagnostics, queue controls and process restart. K07 a moved access/roles to project IDs; K07 b moved dialogue/history/discussion to document identities; K07 c covered workflow, groups and translation memory; K07 d covered collaboration; K07 e covered jobs and other remaining identity consumers; K07 f completed selectors, recovery and the data map.

Append-only migrations V26–V30 preserved frozen predecessors. The final H04 work added corrective V31 for attachment triggers. The original record notes that some workers reached usage limits or could not finish; the integrator completed those remaining scopes rather than recording missing work as passed.

## Coordination rules

Shared files were integrated by inspecting and combining changes. Workers did not reset another checkout, duplicate a writer, merge unrelated files or silently change the common base during testing. UI tests held `Local\ScriptNekoParallelUI` for startup through teardown and used owned synthetic servers. Exit 75 for a busy test slot was not a pass. No private server, paid provider, tunnel or physical-device command was used in these batches.

Historical commits, branch names, failed attempts and individual handovers are preserved in the archive. Individual reports remain in `parallel/`; integrated outcomes belong to [Progress](PROGRESS.md) and [H04 results](../development/H04_RESULTS.md).
