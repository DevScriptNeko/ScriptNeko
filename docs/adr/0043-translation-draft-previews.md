# 0043 — Draft previews use the provider port without a durable job

Status: accepted, 29.09.2026, M05a.

## Context

Sample translation in project settings used the old route and
`process_batch`. A model error could expose exception text. The response did not
identify the draft, and changing the prompt during the call did not invalidate
the result. The editor and queue already share prompt preparation and a provider
adapter; previews need neither another implementation nor another queue.

## Decision

A separate service accepts the project ID, the saved configuration revision and
a prompt/language draft. It uses the existing Provider and build_request.
It checks current credentials before and after I/O, rejects changed context,
and redacts provider errors. The client verifies correlation and view ownership.

A preview is one explicit call without writes to the target/TM/jobs. request_id
does not promise exactly-once execution. There is no automatic retry; another attempt
may incur another charge. Durable file tasks still belong to Jobs.

## Consequences

There is no DB migration or SDK version change. We remove the old endpoint and its
consumers without aliases. We neither hold a transaction during I/O nor
write private drafts to the command journal. We do not recover a result
after a broken connection. The UI explains the potential cost and rejects
late results instead of retrying automatically. A trusted plugin is responsible
for honoring the timeout and avoiding its own hidden retries.

[Contract and examples](../development/TRANSLATION_PREVIEWS.md).
