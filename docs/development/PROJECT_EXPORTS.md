# Project export

This contract exports game files. Full project transfer including history,
tasks, configuration and graphics uses the separate
[project-package contract](PROJECT_PACKAGES.md).

M04f, 25.09.2026. [OpenAPI](../../schemas/project-exports.openapi.json),
[ADR 0019](../adr/0019-project-exports.md).

## Entry point and variants

GET `/api/v1/projects/{project_id}/exports/{kind}` returns a complete ZIP,
Content-Type application/zip, Content-Disposition attachment and Cache-Control
no-store. Query parameters are rejected; kind is only edited or output.
Project ID comes from editor bootstrap or paginated Projects API.

- **edited**: all canonical documents with at least one entry,
  reconstructed by EditExporter from current revisions. Source must remain
  available and consistent with import/recipe; a missing file or conflict does not
  justify silently skipping the document.
- **output**: current files in the output directory. If a file has canonical entries,
  the package contains an EditExporter artifact instead of a stale projection. Other files
  are copied without parsing, including auxiliary .done files as before.
  Only the .progress suffix and symlink/junction subdirectories are skipped.

An untranslated entry (`target_text = NULL`) retains source text
in export. A deliberately saved empty translation (`target_text = ""`) remains
empty. Fallback applies only to `NULL`, not every empty value.

ZIP paths are relative with / separators. A matching linked file or
invalid path rejects the package. Case-insensitive name collisions
yield 409 so the archive can be safely extracted on Windows.
Download filename is `{bezpieczna_nazwa_folderu}_{kind}.zip`; browser
controllers retain their own `{folder}_{kind}.zip` name.

Example with an active session and project ID:

```js
const response = await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}/exports/edited`, {
  redirect: 'error', signal: AbortSignal.timeout(120000)
});
if (!response.ok) throw new Error((await response.json()).error);
if (!(response.headers.get('Content-Type') || '').includes('application/zip'))
  throw new Error('Expected ZIP');
const archive = await response.blob();
// Pass the Blob to your client file-saving mechanism.
```

## Access and data ownership

ProjectExports requires a current active administrator/member account or
current editor guest. edited respects download_allow_user for members
(default true) and download_allow_guest for guests (default false).
A logged-in person without a grant may use edited as a guest if the guest
gate is active and their session has the current password; guest restrictions apply.
Administrators bypass download flags. Inactive accounts cannot borrow guest rights.

output requires an administrator or current member; the guest gate does not
grant that right. Members are subject to download_allow_user. This preserves
the previous distinction between output and editor downloads.

Authorization/canonical-document lists are read in a transaction.
Packing/rendering happens outside the service transaction. Before returning
the ZIP, we recheck account activity, grant/gate/password, download flags,
project presence and recipe assignment. Rejection closes/removes the spool.
The service holds no SQLite lock while building the archive.
EditExporter uses its own short transactions and renderer lock.

Export **is not a pure database read**: EditExporter persists provenance
in export_artifacts and immutable bytes in a bounded cache. It does not publish to output
or change source, translations or history. At M04f, SQLite V7 did not change.
If a later document fails, earlier artifacts can remain as persisted
provenance; no partial ZIP is returned. No new
queue or plugin API was introduced. Format integrations still use Format API.

## Limits and lifecycle

Since the 2026-10-11 security fix, full copies use content addressing:
`<data-dir>/exports/<document-id>/blob-<output_hash>.<extension>`.
Different revisions with identical bytes share a file while preserving separate
provenance. The cache retains at most two new copies per document, protecting
the current projection while publishing the next. An internal adapter's returned
path is a cache path without indefinite availability guarantees; downloads
receive detached bytes, so deleting an older blob does not interrupt sending.

`ExportLimits` defaults to 4 GiB/20 000 files installation-wide
and 1 GiB/10 000 files per project. It also preserves 128 MiB free space
and headroom for atomic publication. Checks/writes share a cache
lock; runtime still requires one process with an exclusive data lease.
Limits can be injected into the adapter, for example in tests; no new UI setting was added.

Retention affects only new `blob-*` files whose hashes are confirmed by persisted
provenance and actual bytes. Legacy `<artifact-id>` and unknown,
changed or unfinished files are retained and count toward usage. Removing them
requires separate review with offline `tools/export_inventory.py`.
Reaching a limit does not undo a committed edit: outbox retains pending
export, and current output stays available until successful retry.
Blob retention deletes neither edit history nor SQLite provenance records.

Default adapter limits: 10 000 files, 64 MiB per file and 1 GiB total
uncompressed data. ZIP adds headers/compression overhead;
1 GiB is not the ZIP file's byte limit. Limits are
ExportArchive constructor parameters, not new user UI/configuration settings.
Canonical-document limits are checked after rendering; earlier parser
input limits also apply. Raw output is copied in 1 MiB blocks,
with totals checked while reading, including if a file grows.

SpooledTemporaryFile keeps ZIP in memory up to 8 MiB, then on disk in
the system temporary directory. Closing the WSGI response closes the stream;
the response callback provides another cleanup path. Build,
final-authorization or send_file exceptions close the spool immediately. The response
is exposed only after the ZIP structure closes and authorization is repeated.
With X-Sendfile enabled, the application still passes a file object, not a path.

All preparation is synchronous. Client disconnection/120 s timeout is not
a cancellation protocol for ongoing rendering. Once sending starts,
already-delivered bytes cannot be revoked. The browser client still
downloads everything as a Blob; spool bounds server RAM, not phone RAM.
Asynchronous exports and streaming client writes remain separate
work. We do not claim multigigabyte-project benchmarks.

## Consistency and errors

Each document has a revision snapshot and source/recipe validation performed
by EditExporter. The file list and successive documents do not form one
whole-project transaction. A file change after reading or final
verification can still precede download delivery. Raw output is
checked by size, mtime_ns and inode before/after copying; this is neither
cryptographic verification nor defense against malicious filesystem replacement.
Assigned recipe names are rechecked before sending;
no global snapshot of recipe content across all documents is created.

Errors return JSON `{success:false,code,error}`: 400 unknown variant/query,
401 no current session/gate, 403 no grant or downloads disabled,
404 missing project/files, 409 source/recipe/output changes or collisions,
413 limit exceeded, 503 storage/database failure. Host paths and storage-exception
details are not exposed. Format errors require inspecting
source/recipe in import. No error is an archive pretending to be success.

## Migration and evidence

GET /editor/{folder}/api/download_edited, /project/download_output/{folder},
both handlers and _build_editor_export_zip were removed. No aliases. _download_allowed
remains a visibility projection for existing buttons; the new service always
checks current rights independently. Since M04g, flag configuration uses
[GuestAccess/v1](GUEST_ACCESS_ADMIN.md). No features or historical data were removed.

After project-card menus were removed (07.10.2026), both variants remain under
the existing Download files button in Editor. `editor-download.js` solely
owns selection/ZIP reads. The popup uses existing
`download.aiTitle/aiDesc/editedTitle/editedDesc` keys and does not call old
global dashboard functions. Project ID comes from bootstrap. The
`output` variant is visible only to logged-in members/administrators authorized
to download; permitted guests receive only `edited`. The server rechecks
current policy during export itself.

Selection persists project ID/variant before the first request. One pending
read blocks both variants. HTTP/MIME failures leave options retryable and do not download
HTML as ZIP. Enter/Space activate selection; Tab/Shift+Tab stay inside the popup;
Escape closes it and restores focus. After error, focus returns to the selected option if
the user is still in that window. Popup generation protects a new workspace
from late completion of an old read.

Escape does not cancel an ongoing read. Switching project tabs suspends
the owner and retains exactly the same request/variant; returning
receives the existing result. Navigation to another project destroys the owner,
aborts the read and starts no late download in the new project.
Closing mobile Menu or moving to the translation field preserves new focus.
Programmatic tabindex=-1 does not add the container to Tab order.

Neko DOM 1/SDK are unchanged. Author/plugin/guest/transfers/access tests
migrated with their calls. The UI fixture uses a separate ExportFixture.

Local/team tests: canonical empty translation, differing edited/output lists,
raw/.progress/.done, ACL/grant/password/retirement during building,
limits/spool/close and failures. UI: both ZIPs, wrong MIME, lookup error, retry,
double click, newer modal and guest downloads. Results/remaining
limitations: [E11_RESULTS](E11_RESULTS.md).


`test_project_exports_ui.cjs` covers the real Editor launcher,
Enter/Space/Tab/Shift+Tab/Escape, both ZIPs, retry and delayed completion
over another project. It also checks retaining one read across switching
to Translator and back, and late rejection after closing Menu or moving
to the translation field. Scenarios use 390/1280 px; HTTP delays/errors are
controlled; actual ZIPs come from a disposable application's backend.
Results: [PROGRESS](../implementation/PROGRESS.md). Physical phone download,
client RAM and large-archive acceptance remain separate.
