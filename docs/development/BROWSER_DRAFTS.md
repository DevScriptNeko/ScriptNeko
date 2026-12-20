# Browser drafts

## Project wizard — K06a

Host publishes scriptneko-installation-id(durable runtime.server_id) and
scriptneko-user-id. browser-scope.js derives account namespace only from these.
Missing account/installation is error, not shared guest. Storage scope is not
HTTP authorization/CSRF.

Wizard has one active account draft in localStorage under
scriptneko: wizard: v1:["installation-id","user-id"]:

```json
{"version":11,"owner":["installation-id","user-id"],"draft":{}}
```

Full validation: static/wizard-drafts.js empty/valid. Stage names independent
of conditional screen order. Access private/team/link; linkDays7/30/90;
tunnelRequested only with link. Pending finalize freezes exact accessPlan,
configuration/roles. Versions1–5 validate before conversion to 6 and never enable
link/tunnel. Explicit later conversions reach the current shape without read-time replacement.
Current writes use version 11. Version 10 introduced the separate `files` stage;
version 11 adds the bounded `automation` object. Older validated drafts gain
Assisted defaults, never autonomous consent. An accepted import/prepared native
selection moves from `start` to `files` with its identities and frozen payload
preserved. Reading does not replace the stored bytes; a later explicit write
publishes version 11 under the usual baseline comparison and Web Lock.

Link token, tunnel result, new-account password never belong to drafts. Uncertain
link creation never auto-recovers/retries after reload; new link requires explicit
rotation/current API revision.

projectId is sole identity; folder/wizFolder are display values. No ID means no
server project resume. Folder changes retain identity. Server draft cards pass
ID; form reads its configuration/revision. Another local active draft must be
finished/explicitly discarded first.

read validates version/owner/content and retains comparison baseline. Async
write/remove(snapshot) use Web Locks across tabs. Changed record conflicts;
never retry automatically against fresh baseline. Dashboard has separate store
instance, so reads do not rebase open form. Project deletion may remove only an
unchanged local record pointing to same ID.

Persist uploadId before ZIP transport; uncertain retry retains ID. Storage error
blocks send; after server result, persist new revision before finalize. Failed
close-save keeps form open. Version9 stores canonical dialogue, image importKinds,
at least1, confirmed dialogueCount/graphicsCount. New drafts select both. Ordinary
uploadIntent freezes name/folder/SHA/import_kinds/initial language pair; after
sending cannot change these/switch native-import protocol. Confirmed project
context remains editable.

Version8 conversion retains old semantics: ordinary import dialogue-only/initial
en-pl, not new graphics scope. Native schema 2→3 selects both while preserving
operation ID/files/pair, no new command. File handles are private/not stored;
retry reselects same files. Confirmed graphics-only projections may finalize
with empty recipe selection; server verifies its own evidence.

localStorage/Web Locks required: loopback/HTTPS and supporting browser. Missing
locks has specific error, no unprotected write path. Draft is not server backup;
clearing site data removes drafts.

## Explicit historical wizard recovery

gtr_wizard_draft is not ordinary input. Recovery control appears only when old
record exists/no current draft. After consent, copy name, proposed folder, prompt,
recipes, engine, glossary, characters only. Converter understands old template;
current format only templates. No project/files/configuration revision/upload
ID transferred. Starts step1, requires new ZIP, no mutation request on recovery.
Original remains; existing projects can open separately by server-issued ID.
Damaged/unknown/foreign current record is preserved/blocked, not empty or executable.
Storage keys are not confidentiality boundaries against access to entire browser profile.

## Editor and review — K06b

scoped-draft-store.js stores session envelopes exactly version 1, scope, records.
Each client validates its model/nested request identity. Bad version/foreign
owner/incomplete IDs block existing-record writes. Read failure is not empty.
New text stays in memory, unsent until complete operation can persist; original
record never overwritten.

| Module | Scope | Record |
|---|---|---|
|review-drafts|installation, account ID|project/document pair, drafts/exact commands|
|editor-drafts|installation, account, account ID, project ID|document/entry IDs, text, revision, optional complete operation|
|entry-commands|editor scope|status/lock by project/document/entry/kind|
|guest editing|installation, guest, guest-session ID, project ID|same editor model|

Keys: scriptneko:<module>: v1:<JSON scope>, never folder identity. Host guest ID is
session-CSRF SHA-256 matching API actor, not displayed Guest-... name. Reentering
login/logout/session rotation may change it; never auto-transfer uncertain intent
between actors.

EditDrafts accepts {storage, key, scope, id?}. New command contains complete project/
document/entry IDs from inception. Never fill missing old request IDs from current
page. Different document under same entry rejected. Lost ACK retries exact text,
revision/operation ID; newer typing stays separate draft. Conflict resolution must
not delete uncertain intent before obtaining its outcome. Review no longer adopts
drafts while loading rows; status/lock also never auto-recover old commands.
Failed command persistence blocks transport in all 3 clients.

Synchronous sessionStorage captures input/onclose. Compare last-read state prevents
another store instance silently replacing changed records. Independent tabs do
not share localStorage for these drafts. Wizard retains async Web Locks.

### Separate overlay window

Popup chooses one lifetime store: same-origin opener session if available, else
its own. Always prefix scriptneko-overlay-recovery:, no dual writes/stale-copy
fallback after failure. Prefix isolates popup/editor even when sessionStorage
is cloned. Closing/reopening from live tab restores exact request; closing whole
tab destroys session, not durable backup. Tab retains own popup reference; next
click focuses it, closed popup creates new window. Folder names never choose a
shared browsing context.

### Explicit text recovery

draft-recovery.js scans historical scriptneko-drafts: *, scriptneko-review-drafts: *
including: v1/old overlay copies. User selects record, reviews text, explicitly
copies into current dialogue; review first selects target input. Old key ID is
description, not target selection. Recover text only, no old revision/operation/IDs.
Originals retained, no server save triggered. Current selected revision applies;
review before normal save. Selection change, lock, uncertain operation block
replacement. Damaged historical data reported/preserved, never executed.

## Notes and read markers — K06c

Notes separate shared account record under Web Locks from synchronous tab draft.
Both validate installation/account-or-guest/project; draft also stores baseline.
This separates committed note/unsaved work, not duplicate writers/arbitrary copy
selection. Conflicts retain both for explicit resolution; foreign/damaged records
never overwritten. [Details/retention/recovery](PERSONAL_NOTES.md).

Comment read markers version account/session+document/entry. Web Locks protects
monotonic snapshot maximum across tabs. Historical ID/time keys prove no new
owner. Task read state comes only from API; old automatic adoption removed.
[Discussion](DIALOGUE_DISCUSSION.md),[tasks](TASKS.md).

## Other persisted commands — K06d

Closed2026-10-02 after branch integration. Every discovered pending-command store
has installation/owner scope/versioned validated envelope. Editor/batch include
project ID; DM/settings are account-scoped. Chat's full original HTTP destination
is immutable across navigation.

| Module | Contract |
|---|---|
|Batch|[BATCH_EDITS](BATCH_EDITS.md)|
|Chat/group management|[CHAT](CHAT.md)|
|Global settings/presets|[GLOBAL_SETTINGS](GLOBAL_SETTINGS.md)|
|Diagnostics clear|[TRANSLATION_DIAGNOSTICS](TRANSLATION_DIAGNOSTICS.md)|
|Queue pause/start|[QUEUE_CONTROLS](QUEUE_CONTROLS.md),[QUEUE_STARTS](QUEUE_STARTS.md)|
|Job control/create/reset|[JOB_CONTROLS](JOB_CONTROLS.md),[JOB_SUBMISSIONS](JOB_SUBMISSIONS.md)|
|Restart|[PROCESS_OPERATIONS](PROCESS_OPERATIONS.md)|

Persist command/operation ID before every send. Compare-and-write blocks foreign
writers; foreign/bad records are not empty. First quota failure retains memory
intent, not reload guarantee. Clear failure keeps original journal/ID; new typing
remains separate. HTTP error after lost ACK proves no absence of prior commit.
Keep exact intent until validated receipt or module-supported explicit local
discard, which never reverses server effects. edit/review may release after strict
conflict/current or locked/current because those originate after receipt lookup.
[Shared helper rules](EDITS.md).

Batch/edit/review/status/lock use edit-receipts.js: complete unique IDs/values,
original operation, safe base revision or base+1. No alternate validator accepting
arbitrarily higher revisions. Old raw commands remain evidence, never adopted,
filled with IDs or sent; recover text explicitly only.

K07e also scopes navigation/launcher/appearance preferences by installation,
account-or-guest/project. Position=document_id/entry ID, not row order. Font,
spellcheck, hook, launcher, overlay do not inherit folder preferences. Historical
keys retained, no auto-import/read; launcher path can be entered explicitly.
Global language/appearance stay global. Native explicit import remains product
feature. [Contract/acceptance](JOB_IDENTITY.md).

K06b tests: scoped stores, edit/review/entry clients/controller/transport, conflicts,
review, overlay windows, actual offline popup close/guest saves. K06c: note store/UI,
comment/task pages/HTTP. K06d: all listed clients/UI/dependent HTTP; integrated
bootstrap/lost ACK→denial→reload→exact retry in 3 engines.
[Results/limits](../implementation/PROGRESS.md).
