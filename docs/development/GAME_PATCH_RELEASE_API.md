# Game patch release API

`schemas/game-patches.openapi.json` describes the HTTP contract. This surface
requires an active administrator, current project authority and ownership of
the operation. It is not exposed as an MCP tool or an AI action.

1. Prepare a normal native export with the explicit `include_images` choice.
2. Wait for that export to become `ready`.
3. POST `/api/v1/projects/{project_id}/game-patches` with a fresh 32-character
   lowercase hexadecimal `operation_id`, its `export_id` and `branding`.
4. Read `/{operation_id}`, or stream `/{operation_id}/events`, until terminal.
5. Download `/{operation_id}/download` when `ready`.

The ZIP has exactly two files at its root: `ScriptNekoPatcher.exe` and
`README.txt`. The EXE contains the manifest, optional banner and delta payloads
in a bounded container read without extraction. The TXT contains generated or
custom README copy followed by the complete mandatory runtime license notices.
Custom README text cannot replace or remove those notices.

Branding consists of plain text `title`, `version`, `author`, `welcome`,
`instructions`, `changelog`, `credits`, `completion`, an `#RRGGBB` accent and
`banner: null` or `{mime: "image/png" | "image/jpeg", data: "BASE64"}`.
An optional `colors` map accepts independent `#RRGGBB` overrides for
`background`, `surface`, `field`, `text`, `muted`, `border`, `accent_text`,
and `progress`. Unknown color keys and non-hex colors are rejected. Missing
palettes retain compatibility with the frozen intent of older operations.
The JSON transport is bounded to4MiB and a decoded banner to2MiB. Banner bytes
are validated by the host builder. No remote image URL is fetched.

Status returns `operation_id`, `project_id`, `export_id`, `state`, `revision`,
`progress: {phase, done, total}`, `can_cancel`, timestamps, `error` and `package`.
States are `preparing`, `cancelling`, `cancelled`, `failed`, `ready`.
`package` contains only size, SHA256, changed file count, payload size, runtime
version and the safe attachment filename. It contains no server/game paths or
banner bytes. SSE sends `event: progress` with this same projection, heartbeat
comments, and a final `revoked` event if access is lost.

POST `/{operation_id}/cancel` with `{}` accepts cancellation durably. A terminal
`cancelled` receipt acknowledges worker exit; a `cancelling` receipt does not
claim that all work has stopped. Ready, failed and cancelled jobs stay terminal.
An identical create request is idempotent; changing its branding or export with
the same operation ID returns409. One nonterminal release is admitted per
installation. An interrupted preparation resumes through its owner's status
request, using the same frozen source/export/branding witnesses.
Immutable branding (including its banner) lives in a separate `intent.json`
attested by the small operation receipt's canonical SHA256. Status, guards and
progress never reread the banner. Progress for the same phase is persisted at
most four times per second; phase changes and completion are persisted at once.

The adapter uses the ordinary plugin export and application plan. It verifies
the immutable originals, delivery hashes, project revision witness, image
selection, profile and source import binding. The final database witness is
held through publication. The builder receives explicit verified paths inside
the imported workspace; this API never selects or writes an installed game.
Every download rechecks the package hash and returns a private ZIP attachment
with `Cache-Control: private,no-store` and `X-Content-Type-Options: nosniff`.

Use a new operation ID after changing the project or correcting a failed
release. `no_changes` means that the chosen export has no changed game bytes;
`runtime_unavailable` means this host distribution lacks its trusted Windows
patcher resource. Failed preparations publish no downloadable partial ZIP.

README and the offline installer select bundled strings from the project's
target locale, with English fallback when that locale has no translation.
The author's browser language does not select release copy. Custom release
text remains exactly as authored; blank optional information sections are
omitted from the installer.

Optional `branding.readme_text` replaces the generated README body with up to
20,000 plain-text characters. CRLF/CR line endings normalize to LF and outer
whitespace is removed. Missing or whitespace-only text selects the ordinary
localized instructions; this field never changes installer Info sections.
Required third-party license notices are always appended to the same README
file, including when the author supplies a custom body. They cannot be
overridden or removed. The scoped browser release preferences retain this
field across reloads; clearing it restores automatic generation.

## Additional files and folders

The creator can upload arbitrary opaque files, including EXE, preserving
game-relative destination paths and folder hierarchy. These files are not
executed. They are embedded inside the same EXE; the outer ZIP still has two
files. Additional destinations cannot collide with native archive paths,
each other, parent files, case variants or `.scriptneko*` private paths.

1. POST `/api/v1/projects/{project_id}/game-patch-files/{upload_id}` with
   `{files:[{path,size}]}` and a fresh canonical 32-character hex upload ID.
2. PUT `/{upload_id}/files/{index}?offset=N` with raw
   `application/octet-stream` parts of at most 4 MiB. A matching replay is
   idempotent; gaps, overlapping mismatches and bytes past the declared size
   fail. GET `/{upload_id}` reconciles committed offsets after a lost reply.
3. POST `/{upload_id}/seal` with `{}`. Poll GET until `sealed`; sealing hashes
   all bytes in the worker. Sealed data cannot be changed through the API.
4. Include optional `extra_upload_id` in the ordinary patch create command.
   The immutable release intent binds both that ID and its receipt digest.
   The worker revalidates ownership, destination compatibility and byte hashes.

Upload status includes `upload_id`, `state`, destination declarations with
`received` offsets, total and received byte counts, part size, error and the
sealed receipt digest. States are `uploading`, `sealing`, `sealed`, `failed`
and `cancelled`. DELETE the upload to cancel or discard unneeded staged bytes;
a release currently preparing from it prevents deletion. The browser retains
the upload reference across refresh, not raw File objects or absolute paths.
Incomplete local selections may require reselecting the files.

Uploads have a 16 GiB declared-size limit, 32 GiB retained staging quota and
one active upload per installation. Additional files retain a separate
4096-file limit; native plus additional files must together fit 8192
destinations and 16 GiB of installed output in runtime 1.4. Earlier runtime
packages retain their 4096-destination bound. Free-space reserves are
checked before admission and during writes. JSON does not carry binary files.
Empty files are supported. Additional-file-only releases are valid even if
the native export has no changed bytes.

The runtime captures existing extra files or their absence under the same
native transaction lock. Replacement originals are retained regardless of
the optional general backup checkbox. Restore replaces them with their first
original bytes and removes files that the patch added. External changes made
after installation stop replacement/restoration. This does not add shell
commands or a plugin-owned installer capability.
