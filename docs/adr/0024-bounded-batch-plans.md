# ADR 0024 — Explicit plans and bounded bulk-edit computation

Status: accepted, M04n, 25.09.2026.

The old adapter mixed preview and write, recalculated regex during apply,
and regenerated copy plans on another click. An uncertain response could lead
to a different intent. Regex execution inside the web process could block it.

Preview/apply are separate project-ID-based v1 operations. A plan contains
concrete targets, text and revisions. Apply delegates to one EditService and
its receipts without recalculation. Copy verifies its source after receipt/CAS
resolution. There is no separate durable-plan system or second writer. Current
administrator ACL checks apply in the service, including replay and before
returning preview results.

Regex retains Python's standard-library re semantics but runs in an isolated
process with a deadline, bounded concurrency and input/output sizes. A thread
timeout cannot guarantee regex interruption. Changing engines could change
supported patterns; a new broker or job server is unnecessary for a bounded
preview. SQLite transactions are not held during computation. The consequences
are explicit documented limits and process-start cost for previews.

The client persists the exact command until resolution, exposes storage limits
and protects the current draft/navigation. Superseded adapters were removed
after client/test migration. V10/SDK/DOM are unchanged.

[Contract and limits](../development/BATCH_EDITS.md),
[shared transaction](0005-conditional-edits.md).
