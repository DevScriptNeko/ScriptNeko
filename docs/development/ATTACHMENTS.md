# Dialogue attachments — M04z

[OpenAPI](../../schemas/attachments.openapi.json), [ADR 0028](../adr/0028-attachment-recovery.md). `Attachments` owns authorization/commands; `AttachmentsWork` owns SQLite metadata, reservations, receipts and queues; `AttachmentImages` handles bounded buffers/files. HTTP uses `project_session`, never client-declared user/role. Gallery/annotation control remains in `static/dialogue-editor.js`.

## API and access

Base: `/api/v1/projects/{project_id}/entries/{entry_id}/attachments`.

- GET returns `{success:true,attachments:[...]}` with `id`, `entry_id`, `filename`, `created_at`, nullable `username`. Filename is metadata, never a client-selected server path.
- POST accepts exactly one multipart `file` and `operation_id`. PNG/JPEG/WEBP/GIF, at most 8 MiB actual bytes. Extension, signature and [pixels across all frames](IMAGE_UPLOADS.md) are checked before reservation. New storage MIME/extension derive from bytes.
- GET `/{attachment_id}/content` returns a bounded image buffer, signature-derived MIME, `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- GET `/{attachment_id}/thumbnail` returns static WebP, at most 256 px per side, without upscaling, respecting EXIF orientation/transparency. It has the same current access/privacy headers and a thumbnail SHA-256 ETag. Lists/dialogue previews use thumbnails; the gallery still downloads full `/content`. The [shared pipeline](IMAGE_DERIVATIVES.md) changes neither original bytes nor receipts.
- DELETE `/{attachment_id}` accepts JSON `{"operation_id":"..."}`. Both command successes return `{success:true,attachment_id:123,operation_id:"..."}`. Refetch the list: command output is not a list snapshot.

No query parameters. Resource IDs are positive JS-safe integers. `operation_id` is 16–128 characters `[A-Za-z0-9_-]`, generated once per intent. Writes require CSRF/permitted origin. Errors: 400 contract, 401/403 access, 404 project/dialogue/image, 409 changed/expired operation, 413 limit, 503 storage/DB or busy decoder. Responses expose no raw exception/disk path.

Reads admit an active authorized account or unlocked guest. After image I/O they recheck account, grant/password and attachment→entry→project relationship. Lists also filter folder/file_key against the entry. Retired projects/deleted entries do not expose files.

Upload needs a logged-in active account and editor access; non-administrators also need `allow_user_uploads`. Existing semantics remain: an account without a grant can enter through enabled guest access, with current password if required, and upload when the flag permits it. Anonymous guests cannot upload. Only administrators delete.

## Durable upload and retry

1. Authorize, read the bounded stream, validate the image.
2. Reserve actor/operation_id in `attachment_operations`, including command/project/entry/byte-SHA-256 fingerprint and random target name. Commit reservation before any image write.
3. A new `BEGIN IMMEDIATE` transaction rechecks access/reservation, writes `.filename.part`, flushes/fsyncs, atomically replaces the target, inserts metadata/receipt/pending event and commits DB.

The request stream is read outside the DB lock. Up to 8 MiB write, fsync and rename occur under the lock so retry/cleanup cannot replace or delete an actively published file. This deliberate SQLite concurrency tradeoff promises neither fixed latency nor an atomic DB/filesystem transaction.

Identical commands return the same receipt without another image. Changed bytes/entry/command type under one key return 409. Retry checks current access/upload flag. Receipts have no expiry or attachment-deleting FK. Retry after deletion returns the old receipt without restoring the image. Since V29, a receipt is also recoverable after entry deletion: project/operation authorization precedes receipt lookup; entry existence is checked only for new writes. New writes against deleted entries remain 404; revoked permission denies old receipts.

A crash after file write but before commit leaves a reservation/file inaccessible through API; retry can finish it. Do not automatically remove the file after an uncertain commit: commit may have succeeded. After 24 hours, an unfinished reservation is eligible for worker expiry, serialized with publication by the DB lock. Its known target/`.part` files enter cleanup. Expired retries return 409; a new upload needs a new operation ID. Unregistered private files are neither scanned nor deleted.

## Deletion, events and cleanup

DELETE removes metadata and records receipt/event in one transaction. A trigger queues the file in `attachment_cleanup`, including cascaded entry deletion. API access ends at commit. Physical deletion is separate: failure neither restores metadata nor disappears silently. Bytes may remain until successful cleanup.

`Attachments.tick()` processes bounded batches, up to 50 per queue. Command `drain()` tries immediately; the supervisor retries in later cycles even after independent job-runner failure. File/Socket.IO failures use fixed log codes and retry no sooner than 30 seconds later. Before unlink, the worker checks for an active record. Journal/queues survive restart; do not manually remove them to “repair” upload.

V29 binds active images through `document_id` and matching `entry_id` FKs. The journal has project FK plus historical `target_document_id`/`entry_id`; completed/expired operations survive target removal. Immutable `storage_folder`/`file_key` prove publication location rather than providing alternate project selection. Cleanup has project FK and its own storage_folder, so it cleans the recorded location after project relocation. Pending reservations require a live target in the project and block deletion until completion/expiry. Retry after folder/file-key change conflicts rather than relocating publication. Terminal state/receipt are immutable.

`attachment_changed` is a durable invalidation intent emitted after commit through presence's current-recipient policy. It may repeat after a crash between emission and acknowledgement. Disconnected tabs have no delivery guarantee: GET is authoritative. Deletion cascades from other modules schedule cleanup; those modules remain responsible for refreshing their views.

`/api/v1/operations/support` exposes counts only: `unfinished_uploads`, `pending_events`, `pending_cleanup`, `cleanup_errors`. No filenames/projects, content, tokens or raw failures.

## Client

The drawing editor captures its entry when choosing an image. Moving to another line does not retarget upload. Double-clicking save creates one command. Uncertain acknowledgement retains the exact Blob/operation_id in tab memory, locks the canvas and offers retry. Invalid JSON/missing valid receipt is also uncertain. Another image requires resolving or explicitly discarding the prior intent.

Discard warns that the image may already be saved. Full reload loses Blob/ID; choosing the file again is a new command. There is no automatic retry or durable browser file queue. DELETE retains its operation_id until resolved and blocks concurrent duplicates. List reads are entry-generation-bound; failures offer retry. A late write cannot replace another line's gallery/draft.

R02/F25.1: thumbnails are accessible named buttons with image position. Enter/Space opens the chosen image. The dialogue preview is keyboard-accessible and opens the last image represented by its thumbnail. Left/right cycle images without changing entry. Previous/next have PL/EN names; the counter is aria-live status. Escape closes; focus returns to the trigger even after list refresh. Trigger IDs derive from stable attachment_id. A removed trigger is not recreated.

Attachment scenarios in `test_collaboration_ui.cjs` cover lost/malformed ACK retry, original-entry binding, duplicates, deletion/retry, list errors, drawing/undo, gallery and keyboard at 390/1280 px. Drawing also covers 360/390/844 px and light/dark. Another dialogue's draft is created before opening the focus-trapping drawing modal; no background typing is simulated. Content is verified before/after ACK. Fixtures permit local blob URLs only from the test origin; WebKit also exposes them to interception. ACK simulation wraps fetch before API initialization, submits actual browser FormData and proves two HTTP 200 responses share operation_id with one listed image. It does not replay binary multipart using route.fetch, whose intercepted WebKit representation damaged the PNG signature.

## Migration and limitations

SQLite V11 adds two tables, indexes and cleanup trigger without rewriting historical metadata/IDs/files. `attachments/{entry_id}/{stored_name}` remains. New reads enforce signature/8 MiB even for old files; rejected files are retained. The original V11 milestone was not a full dimensions/frame/EXIF decoder; current image validation is described by [IMAGE_UPLOADS](IMAGE_UPLOADS.md). Canvas still exports PNG.

Four former `/editor/{folder}/api/attachments/...` and `/editor/{folder}/attachment/{id}` endpoints and four DB helpers were removed without aliases. SDK/DOM versions remained. Deployment needs consistent DB/project-file backup; downgrade restores matching code/DB/files, never edits the ledger. This milestone migrated fixtures only. Physical-phone, complete decoding and power-loss acceptance were separate scope.

Evidence: `test_attachments.py` local/team, `test_migrations.py` V10→V11, `test_collaboration_http.py`, `test_collaboration_ui.cjs`; results in [PROGRESS](../implementation/PROGRESS.md).
