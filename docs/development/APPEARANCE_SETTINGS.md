# Theme selection — H02

Selection foundation: 11 October 2026; alpha-preserving images and preset
formats updated on 26 October 2026. `services/appearance_settings.py` owns authorization
and command contracts; `AppearanceSettingsPort` owns reads/publication.
`adapters/appearance_settings.py` uses an explicitly supplied package
registry and `Config`. The HTTP controller in `appearance.py` delegates to
the service; `static/appearance-settings.js` manages form state.

This selects a global web package. It changes neither theme API 4, DOM
contract, independent light/dark preference nor native-overlay CSS selection.
[Theme guide](../APPEARANCE.md), [OpenAPI](../../schemas/frontend.openapi.json).

## Appearance transfer: ZIP archive

`services/appearance_transfer.py` authorizes import/export; its
`AppearanceTransferPort` delegates archive format to
`adapters/appearance_transfer.py`. This is a portable **appearance-data preset**
bound to an installed base package. It neither installs nor executes
HTML, Jinja, CSS, JavaScript or plugins. The base package, such as `neko`, must
exist on the destination installation; its default assets remain package-owned.
An appearance-settings file therefore does not become a code installer.

POST `/api/v1/settings/appearance/export` accepts exactly
`{"template":"neko","customization":{...}}` as JSON. The server returns ZIP
`<template>_scriptneko_theme.zip` as an `application/zip` attachment.
It exports the **current form draft**, including unsaved palettes
and assigned, already-uploaded images; it neither substitutes saved customization
for the supplied draft nor writes configuration. The same token,
color, slot and local SHA-256 contract applies as for ordinary saving.
CAS revision, receipts, accounts, projects, secrets and other settings do not
enter the archive. JSON body limit is 4 KiB.

JPEG-only exports retain version 1 compatibility. Exports containing a
transparent PNG use version 2; import accepts both versions. Version 1 permits
JPEG images only, while version 2 permits JPEG and normalized RGBA PNG images.
A JPEG-only version 1 archive contains:

```text
appearance.json
images/<sha256>.jpg      # only images assigned to sidebar/topbar
```

The UTF-8 manifest contains exactly `format`, `version`, `template`
and `customization`:

```json
{
  "format": "scriptneko.appearance",
  "version": 1,
  "template": "neko",
  "customization": {
    "palettes": {"light": {"primary": "#6940d9"}, "dark": {"primary": "#b599ff"}},
    "images": {"sidebar": null, "topbar": null}
  }
}
```

`null` restores the base package's default image, including its transparent
PNG. A version 2 archive uses the same manifest fields with `"version":2` and
stores transparent images as `images/<sha256>.png`. Identical images in both
slots occur once in ZIP. Stored JPEGs and PNGs
transfer **without changing bytes, SHA-256 or recompression**; export/import cycles
do not reduce quality. Output contains neither system times
nor arbitrary author metadata. Exporting the same draft is deterministic.

POST `/api/v1/settings/appearance/import` accepts exactly one multipart
`archive` file without form fields/query. It returns
`{"success":true,"values":{"template":"neko","customization":{...}}}`.
The response creates a GUI draft. Import publishes only validated,
deduplicated rasters into public storage; **it changes neither active package,
palettes, revision nor receipt**. Only ordinary Save submits the existing
CAS command to `/api/v1/settings/appearance`. Discarding a draft does not delete files
that other open tabs may use; shared storage limits of
128 files / 64 MiB apply.

ZIP is not extracted into a directory. The reader allows only the manifest
name and `images/[0-9a-f]{64}.jpg`, or `.png` in version 2, at most 3 entries.
The extension must match the decoded format. It rejects duplicate
entries/JSON keys, unknown fields, symlinks, directories, encryption,
unknown packages and other data types. ZIP stored/deflate is allowed; limits
are 16 MiB + 64 KiB archive, 16 KiB manifest and 8 MiB per raster,
for both declared sizes and bounded reads. Images must
exactly match manifest references. Full decoding checks JPEG/RGB or static
8-bit PNG/RGBA, at most 1920×1920, SHA-256 and absence of EXIF/ICC/comments or
other metadata. This includes markers after JPEG scans, PNG chunk integrity
and rejection of extra/trailing PNG data.

All entries/rasters are checked before first publication. Storage
limits cover the whole package; write failure rolls back only
newly created files and removes temporary files. Existing rasters remain
untouched; repeated import deduplicates by SHA-256.

Both endpoints require current administrator session, CSRF and same-origin.
Authorization precedes data processing. ZIP/images decode outside
the identity transaction; session/role are rechecked under the DB
lock before import publication. Export rechecks permissions before
returning data. Errors: 400 invalid archive/data or unavailable package,
401/403 session/permissions/CSRF/origin, 413 data/storage limits,
415 invalid request type, 503 unavailable store. There are no old-API aliases.

Public types: `AppearanceDraft`, `AppearanceArchiveManifest`
and `AppearanceImportReceipt` in `docs/appearance-customization.d.ts`.
`tests/test_appearance_transfer.py` covers lossless transfer of both
palettes/images between stores, deterministic draft export, invalid
formats/unsafe entries, no partial publication, whole-package limits,
disk-failure rollback and authorization revoked before publication.

## Contract

GET `/api/v1/settings/appearance` returns `success`, `revision`, `templates`,
`errors`, `configured` (saved preference), `selected` (effective package)
and `customization` (both-mode palettes and public-image identifiers).
When a package is unavailable, `selected` is Neko, but reading **does not overwrite**
`configured`. Repairing the package and restarting restores the previous selection.

POST to the same address requires exactly:

```json
{
  "revision": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "operation_id": "f64e2de4-4b36-490e-9b70-0d01a12f997c",
  "values": {
    "template": "neko",
    "customization": {
      "palettes": {"light": {"primary": "#6940d9"}, "dark": {"primary": "#b599ff"}},
      "images": {"sidebar": null, "topbar": null}
    }
  }
}
```

Use the GET revision and a new command ID. Revision is 64 lowercase hex characters;
ID has 16–128 `[A-Za-z0-9_-]` characters. Theme ID follows the package contract:
`[a-z][a-z0-9_-]{0,63}` and must exist in the catalog. Unknown fields, query, old
`{template: ...}` body and non-JSON are rejected. The raw-body
4 KiB limit is set before security middleware reads JSON.
`customization` is optional in a partial package-change command;
omitting it preserves saved customization. The GUI sends both fields.
Empty palettes mean selected-package defaults. Each mode has a separate
palette. Allowed tokens: `primary`, `bg`, `surface`, `sidebar`, `text`,
`text-soft`, `border`; values must be `#RRGGBB`. Apart from local image
IDs, neither URLs, CSS code nor HTML can be stored.

Response 200 contains `success: true`, `selected`, new `revision`, the same
`operation_id`, `replayed` and effective `customization`. Other open pages need refresh
to apply new HTML/CSS packages; the editor is not reloaded automatically.

| Result | Meaning |
|---|---|
| 400 | Invalid command/query or unavailable package |
| 401/403 | No current administrator session/role or CSRF/origin rejection |
| 409 | Old revision, ID reused for another command or change after the stored operation |
| 413/415 | Body limit exceeded or incorrect content type |
| 503 | Unavailable store or damaged acknowledgement state |

After conflict, retain selection and explicitly GET the current catalog.
Without valid acknowledgement, retry the **identical** command, including
ID/revision. Do not automatically create a new ID/revision for retry.
Clients must also handle non-JSON HTTP-layer responses.

## Publication and storage

The service checks current credentials, validates the command and rechecks
account/session/role before publication in a unit of work with a SQLite write
reservation. Lock order: **identity DB → configuration**. Revocation
before publication prevents writes, including receipt reads.

No disk scanning, rendering or theme-code execution occurs
under the DB lock. The adapter uses the catalog discovered at application startup.
Catalog reads use an authorized identity snapshot.

The SHA-256 revision covers saved preference, valid package metadata
from the registry, customization and nonce. It excludes secrets/other settings. Changing
plugin/global settings does not conflict with theme selection; changing
the catalog after restart does. It is a configuration/catalog revision, **not a
CSS/HTML content hash**. Deploy package changes following the theme guide.

`UI_TEMPLATE`, `APPEARANCE_CUSTOMIZATION` and `APPEARANCE_SETTINGS_STATE` publish in one atomic
Config write. State contains nonce and **latest selection receipt**: actor, ID,
command fingerprint and resulting revision. Other configuration fields are
preserved. Write failure does not change in-memory state. Repeating the latest
command by the same actor returns its receipt without another write.

Nonce changes for every new command, including an unchanged selection.
Changing away and back to an earlier theme does not revalidate
an old form. The registry is limited to the last operation, not
full ID history. Restart preserves receipt. Restore, manual selection
change or catalog change can invalidate replay. A damaged receipt
yields 503 instead of resetting protection. Configuration backup includes state;
there is no DB migration or new dependency.

## Form and verification

The controller retains revision, draft and uncertain command in tab memory. Reopening
the tab does not replace selection. Load current themes requires
confirmation before replacing a draft; only successful read clears retry/conflict state.
No new write can start during reading/writing. Failed reads
retain the previous command. After uncertain outcomes, Retry theme selection
is available while the selector stays locked. Refreshing the whole page removes
tab state but does not undo a committed server change.

## Graphics and GUI preview

POST `/api/v1/settings/appearance/images` accepts one multipart file
`image`, without query/extra fields. It requires current administrator session,
CSRF and same-origin. Identity is checked first; decoding
then runs outside the DB transaction. File limit: 8 MiB; shared image policy
limits dimensions to 8192 px and 16 million pixels. Static
JPEG, PNG and WEBP are accepted; SVG/animation is rejected.

`AppearanceImages` corrects EXIF orientation and scales to at most 1920×1920.
Images containing non-opaque alpha are stored as lossless normalized RGBA PNG;
opaque images retain JPEG normalization. EXIF, GPS and other metadata
do not enter output. User filenames are not used
in storage. The processed image's SHA-256 is its ID, so retrying the same
file creates no extra copy. Publication uses a temporary file,
`fsync` and atomic `replace`. `<data-dir>/appearance-assets` is limited to
128 files / 64 MiB; upload collection is not unlimited.

Upload returns `success`, `id`, `width`, `height` without changing
saved appearance. Only a settings command assigns IDs to
`sidebar` / `topbar` slots; nonexistent IDs are rejected. Images are explicitly public
decorations at `/appearance/images/<id>.jpg`. This established URL remains
valid for both formats; the response uses the actual `image/jpeg` or `image/png` MIME,
`nosniff`, ETag and long caching. They are not private project attachments.
Restoring a default image stores `null`; it neither deletes images from other
open previews nor changes project media.

`appearance-customization.js` solely owns page-wide customization,
loaded in host `appearance_assets.html`. The JSON snapshot is
safely serialized through Jinja `tojson`. Preview uses only
validated CSS properties and local image URLs. The mode observer belongs
to page lifetime, not editor cycles; BFCache retains the same instance.
GUI palette changes do not change the browser's selected mode. An uncertain command
also locks palette/image editing and retries the exact same payload.
Public types: `docs/appearance-customization.d.ts`.
Installation backup/data copying preserve `appearance-assets`
and configuration; private project archives do not export global appearance.

`test_appearance_customization.py` checks authorization, CSRF/origin,
limits, unsafe data, metadata stripping, public reads without
traversal, deduplication and conditional write/retry. UI tests cover GUI,
separate palettes, both image slots, reload, restoring defaults,
lost ACK and laptop/mobile views. Neko declares default transparent PNGs
for sidebar/topbar in manifest `default_images`, independently for both modes.
The host resolves declarations to package-asset URLs; `null` customization
restores the actual default image and preview. Default PNGs retain
alpha and are neither uploads nor new configuration entries. New transparent
uploads also retain alpha. Images flattened by an older version need the
original transparent file uploaded again; no automatic background removal or
reconstruction is attempted.

`test_appearance_administration.py` checks local/team, rights revoked before
publication, two writes with the same revision, store restart, disk failure,
settings independence, catalog changes, fallback, limits and contract errors.
`test_frontend_http.py` validates real responses against OpenAPI.
`test_appearance_settings.cjs` and `test_appearance_settings_ui.cjs` cover
retry, conflicts, retained drafts and failed reload. Existing theme-migration
tests confirm diagnostics/fallback on mobile in both modes.
Author/package tests still check discovery/rendering.

Results: [PROGRESS](../implementation/PROGRESS.md). H02 closes appearance part AH02.
`/api/v1/settings/appearance` applies after [H03](HOST_API_V1.md);
old `/appearance/api/settings` was removed without an alias. H04 is the shared regression gate.
