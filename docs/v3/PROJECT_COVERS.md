# Project covers

Project settings → General owns an independent cover resource. Active administrators can upload or remove the image. All currently authorized project viewers, including authorized guests, can read it. Project cards use the same canonical project ID and authenticated thumbnail endpoint. A folder name, client filename or supplied MIME never selects a path.

`schemas/project-covers.openapi.json` is the public HTTP contract. The module is split into `services/project_covers.py`, SQLite persistence and a session/CSRF HTTP adapter. `static/project-cover.js` owns its own form and lifecycle; cover changes do not submit or invalidate translation configuration drafts. It validates confirmations against the immutable operation ID, selected image SHA-256 and byte count. The source `File` remains available for an explicit retry after an uncertain acknowledgment. Leave the tab open until that operation is confirmed. Browser refresh is not a retry mechanism.

## Storage and validation

Migration 35 creates one bounded SQLite BLOB per project and command receipts. Current image, monotonically increasing version and receipt commit in one transaction. There is no second filesystem authority or publication gap. Installation backups already copy the SQLite database, so include covers and receipts. Retiring a project removes the current image while retaining command evidence. Replacing an image releases its prior BLOB; the table cannot accumulate abandoned uploaded files.

The host fully decodes original image bytes using the shared image validation policy: PNG, JPEG, WebP or GIF, at most 5 MiB, 8192 pixels per side, 16 million pixels per frame, 100 frames and 64 million pixels in an animation. Empty, damaged, disguised and SVG content is rejected. Filename extensions are not trusted. Bytes are preserved, **not re-encoded**, so idempotent retry binds the exact uploaded content. PNG CRCs and each animation frame are checked before publication. The server returns MIME derived from the validated signature.

Images are served with `no-store` and `nosniff`. Every content request rechecks current membership or guest grant; a previously known content URL does not grant access after revocation. An optional revision query requires the exact current revision and prevents a stale card from silently showing an unrelated newer cover.

The project-card and saved-cover preview request `/cover/thumbnail?revision=...`:
a static WebP fitted within 640 pixels per side, without upscaling. It applies
EXIF orientation and strips image metadata. `/cover/content` intentionally serves
the original bytes. The thumbnail ETag describes its actual bytes; the revision
query still validates the original resource. Uploads/imports prepare the durable
private cache outside core writes; existing covers generate it lazily. See
[shared image derivatives](../development/IMAGE_DERIVATIVES.md).

## Concurrent changes

Read `GET /api/v1/projects/{project_id}/cover` before writing. Upload via multipart PUT with `revision`, `operation_id` and exactly one `file`. Removal uses DELETE JSON containing the same two command fields. Reusing an operation ID with another command returns `operation_conflict`. Exact retry returns its original receipt even if another administrator later changes the cover. A new command requires the current revision; stale commands return 409. Versions prevent A → B → A from accepting an old revision. Identical current bytes are a no-op but still produce a durable receipt.

The settings form keeps an uncertain command separate from the selected image. It offers an explicit retry of the original command and locks new edits while that outcome is unresolved. A definitive conflict preserves the selected local image and requires reloading the current cover before a new save. Pending commands continue to settle across navigation between workspace tabs.

## Verification

`tests/test_project_covers.py` covers local and team profiles, original bytes, ACL/revocation/guest access, current revision content, hostile payloads and decoded limits, two concurrent writers, A → B → A, exact receipt replay, command collisions, rollback, committed-but-lost acknowledgment, independent translation configuration and the public schema. No test changes live Island data or calls an AI provider.

Targeted acceptance on 2026-10-06: 16 cover HTTP/service scenarios passed, two additional SSR project-card assertions passed after integration, and seven Node client scenarios passed. Two storage invariant scenarios reject incomplete NULL combinations, text instead of BLOB bytes, malformed digests, unsupported MIME, empty content and invalid versions; a complete image and an all-NULL removal tombstone remain valid. SQLite CHECK constraints explicitly reject partial NULL metadata rather than relying on three-valued comparisons. Write response schemas require `operation_id` through the `Confirmation` contract.

`tests/test_project_cover_ui.cjs` passed in Chromium and WebKit on a separate disposable installation: mobile PNG selection and preview, English/Polish labels, real multipart PUT and exact original content, the administrator dashboard card, member-only settings and server-rendered project card, real DELETE and empty-cover fallback. It creates and retires its own project and blocks external hosts. The client responds to the canonical `i18n:changed` event without discarding selected bytes. Strict TypeScript for the cover controller passed. Related project projections and migrations passed 78 checks (`test_dashboard_http`, `test_projects_service`, `test_projects_http`, `test_migrations`). The browser form is independent of the translation configuration form; it is included by the host runtime, while Neko owns its styling.
