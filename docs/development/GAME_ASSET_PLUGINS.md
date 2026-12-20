# Game Asset API 1 / PackageCodec API 2 / SDK 2.21

For the agreed scope of engine-plugin rewrites and the distinction between
implemented features and planned profile packages, see
[the new game plugin standard](NEW_GAME_PLUGIN_STANDARD.md).

Game engine plugins provide reversible archive, scenario and image codecs. The
host owns projects, authorization, immutable source storage, progress, lineage,
disk admission and publication. There is one plugin API (2), one native asset
contract (1), a distinct multi-file PackageCodec contract (2), and the existing document Format API (1); there are no legacy
identity aliases. Python uses `project_id`, JavaScript uses `projectId`.

## Install and discover

Install optional native codec dependencies on Windows with
`./Install.ps1 -GameAssets`. The bundled native plugins declare exact tested
NumPy, cryptography, Numba and llvmlite versions, also pinned in `uv.lock`.
KiriKiri uses bounds-checked JIT kernels for TLG6; it does not silently fall back
to a slow decoder. The host does not
silently install a community plugin's dependencies. Install them explicitly,
then enable the plugin and restart. The new-project wizard discovers profiles
from the active registry. Games are never a fixed array in frontend code.

### Create and export a native project in V3

1. Open **Global Settings → Plugins** as an administrator. Engine plugins are
   optional; the previous engine packages were archived locally on 2026-10-22
   for an independent rewrite and are not discovered automatically. Install an
   explicitly supported new engine package and enable it. No API key is required
   by local codecs. If dependencies are missing,
   run `./Install.ps1 -GameAssets` and restart the server before continuing.
2. Choose **New project**, enter a title and select manual or AI-assisted work.
   **Choose… → Installed games** can discover Steam, GOG and Epic installations
   for a local Windows administrator. It detects active plugin profiles from
   their source paths and SHA256 fingerprints; ambiguous or unverified editions
   require an explicit choice. This is a local transport into the same native
   importer, not another engine parser. See [project imports](PROJECT_IMPORTS.md).
   Alternatively, choose a folder or expand **Expert mode**, enable it and
   select a game/edition profile. Use **Choose archives** to select
   `scene.int`, `image.int` or both. Only selected
   sources are imported; an image-only project does not require a dialogue recipe.
   Profiles with duplicate archive basenames show a separate picker per declared
   source path. Unique basenames bind to their one declared source path.
3. Continue the wizard. Upload and extraction progress stays in the same window.
   Complete the normal glossary, optional AI and access steps. Closing/reopening
   restores the durable operation. An unfinished browser upload asks for the
   original files again; an accepted local-library import resumes from its frozen
   source evidence and fails if those sources changed. A local selection not yet
   accepted for import must be selected again after a page reload.
   It never starts paid translation automatically.
4. Edit dialogues in **Editor** and image frames in **Graphics**. Native export uses
   approved image versions. Open **Download files → Game files (original format)**
   to prepare rebuilt files, then **Download all files (.zip)** to retain their
   relative game paths in one download. Individual files remain available in a
   collapsed list. This ZIP transports native output, with no project-package
   metadata; it is not a new native game container. The separate project-package
   ZIP transfers ScriptNeko project data and native baselines to another host.

Changing a plugin's enabled state takes effect for new requests. Reload the
wizard's profile list after a change. Code/dependency upgrades require a restart.

## Manifest and setup

```json
{
  "id": "my_engine",
  "name": "My engine",
  "version": "1.0.0",
  "api_version": 2,
  "min_sdk": "2.9.0",
  "entrypoint": "plugin.py",
  "enabled_by_default": false,
  "capabilities": ["formats", "archive_codecs", "image_codecs", "game_profiles"],
  "formats": ["my_engine:scenario"],
  "archive_codecs": ["my_engine:archive"],
  "image_codecs": ["my_engine:image"],
  "game_profiles": ["my_engine:game-pc"],
  "settings": {}
}
```

```python
from scriptneko.sdk import profile_from_dict
from .archive import ArchiveCodec
from .scenario import ScenarioFormat
from .image import ImageCodec

def setup(context):
    context.register_archive_codec(ArchiveCodec())
    context.register_format(ScenarioFormat())
    context.register_image_codec(ImageCodec())
    context.register_game_profile(profile_from_dict(PROFILE))
```

IDs must be declared in the manifest and belong to the registering plugin's
namespace. Dependencies referenced by a profile can belong to other plugins.
Only import public types from `scriptneko.sdk` and testing helpers from
`scriptneko.sdk.testing`; do not import host runtime, persistence or Flask.
Callbacks complete synchronously. Async callbacks and generators are rejected.

## Configuration preflight (SDK 2.10)

Archive codecs, image codecs and format adapters may implement the pure optional
`validate_config(config) -> None` callback. Plugins using it declare
`min_sdk: "2.10.0"`. The host supplies an independent JSON copy and rejects
asynchronous callbacks, deferred results and any return value other than `None`.
Reject invalid parameters or missing game-specific strategies with `GameAssetError`
(asset codecs) or `FormatError` (formats). Do not perform file I/O or modify host
state in this callback; lazy plugin calls run it in a read-only operation.

The profile catalog, native import and export resolve every selected rule's
configuration, even when the archive has no matching members or export has no
changes. This protects resumed imports and cached workspaces from a removed or
changed parser variant. Only selected sources must be available.

CatSystem2 supplies a closed registry of explicitly versioned CST/HG3 strategies
inside its existing engine plugin. See [parser patch authoring](CATSYSTEM2_PATCHES.md).
There is no host-level executable recipe, guessed variant or dynamic code import.

## Streaming archives

Declare `api_version=1`, `codec_id`, semver `version` and boolean `can_write`.

- `inspect(source, config) -> ArchiveIndex`
- `read_member(source, index, member_key, output, config) -> None`
- `rebuild(source, index, replacements, output, config) -> None`

The source is a read-only seekable stream with bounded reads. Replacements map
stable member keys to read-only streams. Output is a new, bounded seekable
stream. No filesystem paths or descriptors are provided. Read/write in chunks
of at most 8 MiB; never load a multi-gigabyte archive in one byte string.

Return `ArchiveMember(key, name, size, state)` objects in an `ArchiveIndex`.
Names are portable relative POSIX paths. The host rejects traversal, reserved
Windows names, links in managed paths, duplicate keys and case collisions.
Private state may hold validated offsets and codec metadata. Preserve entry
order, name encoding, encryption, padding, flags, checksums and unknown data.
The host bounds archives to 16 GiB, individual members to 256 MiB and the index
to 100,000 members; a codec must additionally enforce its format's own limits.

The declared member size must match the bytes emitted by `read_member`. Make
the representation explicit: a standalone compressed image/script envelope can
remain native bytes for its image/format adapter to parse. Do not silently
expand it under a variant whose declared sizes describe the stored file.

Native export verification can read unselected members to prove preservation.
A supported transport must provide those bytes without interpreting an unknown
inner format. An explicit stored-byte variant can copy an opaque wrapper while
its writer still refuses changes to unsupported families. This does not permit
decryption, access-control bypass or claiming that the opaque resource is editable.
Keep the original and replacement writer gates separate from preservation reads.

An empty replacement set returns the exact original bytes. `can_write=True`
must mean a real tested writer, including the declared profile variant.

Freeze canonical offsets, typed configuration and input/output/replacement maps
before invoking stream or mapping callbacks. Later writes must use those private
facts, not caller-owned snapshot objects or fresh lookups into mutable maps.
Preserve bounded source read positions across output callbacks and reject file
aliases where identities are available. Include owned adversarial fixtures for
these cases as well as ordinary native round-trips.

If a supplied loader manifest/catalog explicitly binds an edited native file by
CRC, hash or size, update it through a separately proven package contract or
withhold that selection. Do not disable its checks. A native round-trip alone
does not establish external loader acceptance or game-runtime behavior.

## Scenarios

Use the existing `Document` / `Unit` and `register_format`. Native adapters used
by game profiles additionally expose their own semver `version`. The adapter
version is separate from its plugin manifest version and is pinned by each
profile; native profiles reject adapters without an explicit codec version.
`parse(raw, config)` and `render(document, translations, config)` remain pure
byte transformations. Preserve commands, unit identity, speaker context and
format metadata. Rebuild offsets after changing string lengths. Never drop
unencodable characters or silently change the source encoding.

## Images and animation frames

Declare the same codec metadata as archives, then implement:

- `decode(raw, config) -> ImageDocument`
- `encode(document, replacements, config) -> bytes`

`ImageDocument` retains the original native bytes and a tuple of
`ImageFrame(frame_id, png, width, height, state)`. Each native frame has one
stable identity and editable PNG. Replacements map frame IDs to PNG bytes.
Keep geometry, offsets, alpha, attributes, frame order and untouched native
frames. A flattened composite preview must not replace source layers/frames.
The host invokes `encode` also for an empty replacement set, so the codec can
check its snapshot and pinned configuration. This case must return the exact
original native bytes; returning different bytes is a contract error.
Unsupported variants fail explicitly. Native images are bounded to 128 MiB;
each PNG to 32 MiB and 16 million pixels. Total decoded PNG data is bounded per
document to 256 MiB and 128 million pixels across at most 4096 frames. These are
collection limits, not permission to allocate all decoded RGBA frames at once:
plugins must reserve working pixel buffers and retained PNG bytes before
allocation. Large native frame collections should decode serially and release
each frame's scratch buffers before proceeding. The host retains its separate
128 MiB aggregate pending-input budget and four-worker limit; advertising
`parallel_decode` requires an independently bounded decoder. Individual engine
variants may impose stricter native bounds. Dialogue documents remain limited
to 64 MiB; image budgets do not raise script, upload, attachment or replacement
PNG limits.

The 128 MiB native-image and 128-million document-pixel envelopes require
SDK 2.17.0. A plugin that needs these expanded limits must declare
`min_sdk: "2.17.0"`, so older hosts reject its manifest before import. The
Package API2 language context still has its independent SDK2.16.0 minimum;
the larger image envelope does not introduce another package API or route.

## Shared native rasters (SDK 2.11)

Plugins using these helpers declare `min_sdk: "2.11.0"` and import them from
`scriptneko.sdk`. Do not import a private module from another plugin or copy its
PNG/atlas implementation.

```python
from scriptneko.sdk import RasterImageCodec, decode_png_rgba, encode_rgba_png

codec = RasterImageCodec("my_engine:image", version="1.0.0")
codec.validate_config({"format": "webp"})
document = codec.decode(original_bytes, {"format": "webp"})
width, height, rgba = decode_png_rgba(document.frames[0].png)
edited_png = encode_rgba_png(width, height, edited_rgba)
native_output = codec.encode(document, {document.frames[0].frame_id: edited_png},
                             {"format": "webp"})
```

The helper implements Image API 1 for native `png`, `jpeg` and `webp`, with one
explicit `format` key and a snapshot bound to codec ID, version and configuration.
A thin engine subclass may restrict the allowed formats. No source paths, game
logic or network services belong in this codec. Pillow is a host dependency;
WebP requires its normal libwebp support.

PNG/WebP changed output must re-decode to the exact requested RGBA pixels.
WebP is emitted as genuine lossless VP8L with `exact=True`, preserving RGB under
transparent pixels. Still VP8 input can be represented as VP8L within the WebP
container; a game recipe must independently verify its runtime's support. Native
animation is rejected because frame timing requires a dedicated codec. JPEG
edits which cannot be represented exactly fail with `nonrepresentable`.

Metadata and native trailers are retained where permitted by the format. PNG
unknown unsafe-to-copy chunks are dropped after pixel edits as required by the
PNG safe-copy rules. No-op output is always byte-identical. Display PNG views
exclude source metadata that would apply an unintended orientation/color change
in the browser; the original metadata remains in the native snapshot.

PNG framing has a separate 16,384-chunk budget: legitimate large atlases may
split IDAT into 8 KiB pieces. This does not raise native byte/pixel, frame,
decompressed metadata or animation limits. Chunk validation remains linear.

A native raster exceeding a safe single-frame budget becomes stable spatial
2048-pixel tiles (`tile-row-column`); smaller rasters retain frame ID `0`. Export
joins tiles back into the same native canvas and container, preserving all
unedited pixels. The helper accepts native bytes up to the shared 128 MiB limit,
but retains its own stricter 64-million-pixel canvas limit, plus normal
per-frame/aggregate host limits before allocation. Splitting never raises
those limits or resizes artwork. Replacement frame dimensions are immutable.

`decode_png_rgba(bytes)` returns `(width, height, rgba_bytes)` for a bounded PNG
frame. `encode_rgba_png(width, height, rgba_bytes)` returns its PNG representation;
RGBA input must contain exactly four bytes per pixel. The helpers are pure byte
transformations, and `RasterImageCodec.parallel_decode` permits independent host
workers. Codec `encode` remains serial through the normal native workspace.

## Declarative game profile

Profiles are validated JSON, not executable recipes or shell command strings.
Use `profile_from_dict` / `profile_to_dict` as the canonical serializer:

```json
{
  "profile_id": "my_engine:game-pc",
  "version": "1.0.0",
  "name": "Example game",
  "engine": "Example engine",
  "edition": "PC edition 1.0",
  "description": "Supported original archive set.",
  "sources": [{
    "name": "data.arc",
    "sha256": null,
    "archive": {"codec_id": "my_engine:archive", "version": "1.0.0", "config": {}},
    "rules": [
      {"pattern": "scenario/*.sc", "kind": "dialogue", "codec": {"codec_id": "my_engine:scenario", "version": "1.0.0", "config": {}}},
      {"pattern": "images/*.img", "kind": "image", "codec": {"codec_id": "my_engine:image", "version": "1.0.0", "config": {}}},
      {"pattern": "*", "kind": "passthrough", "codec": null}
    ]
  }]
}
```

Use SHA-256 pins for certified editions; an engine-generic profile can omit the
fingerprint. Matching uses case-sensitive glob patterns, not arbitrary regex
or executable transforms. It follows Python `fnmatchcase`, so `*` may include
portable `/` separators. Multiple editable rules matching one member are an
error; passthrough is the fallback. Unknown members remain in the original
archive and are copied through export. Config is bounded JSON and frozen in
profile objects. The host passes an independent JSON copy to each codec callback;
callbacks must not rely on configuration mutations persisting between calls.

### Explicit rule exclusions (SDK 2.14)

`GameAssetRule(pattern, kind, codec=None, excludes=())` accepts a tuple of
portable, case-sensitive glob patterns. JSON uses the optional array
`"excludes"`. A rule matches only when its positive pattern matches and none
of its exclusions match:

```json
{"pattern":"*","kind":"image","excludes":["opening.mpg","movies/*"],
 "codec":{"codec_id":"example:image","version":"1.0.0","config":{}}}
```

There is no first-match override. Passthrough remains the fallback, and
multiple matching editable rules are still an error. A literal passthrough
that also matches an editable rule is an invalid, unreachable declaration;
put that path in the editable rule's exclusions instead. Inspection, import,
cached manifest validation, export and transferred project lineage all apply
the same predicate. Excluded members are kept as original native bytes.

Exclusions are bounded to 256 per rule and 256 across one container, with
duplicate patterns rejected. Native plugins using this field declare
`min_sdk: "2.14.0"`. This avoids treating a movie as an image and allows a
fingerprinted patch-order recipe to exclude ineffective base copies without
listing every editable file or giving passthrough a second meaning.

## Resumable HTTP intake

The host uploads original archives in bounded parts. It does not send a complete
multi-gigabyte archive in a single HTTP request or load a whole browser `File`
into memory. The server's global request-size limit remains unchanged.

1. `POST /api/v1/game-assets/imports` accepts JSON with exactly `name`, `folder`,
   `profile_id`, `profile_version`, `operation_id`, `source_locale`, `target_locale`
   and `files`. Each file descriptor
   contains `name` and `size`. The client creates and persists the 32-character
   hexadecimal operation ID before sending the plan. The import ID is that same
   ID; its profile, name, folder, canonical language pair and source descriptors
   are immutable.
   The JSON manifest is bounded to 64 MiB, with at most 8192 source descriptors.
   Source names are portable relative paths of at most 1024 UTF-8 bytes.
2. `PUT /api/v1/game-assets/imports/{id}/sources/{source-name}/parts/{position}`
   sends an `application/octet-stream` body of at most 8 MiB and its lowercase
   SHA-256 digest in `X-Part-SHA256`. Encode source-name path segments separately.
   Position is the byte offset, aligned to 8 MiB; the final part has the exact
   remaining source size. Parts are idempotent only when their bytes match.
3. `POST /api/v1/game-assets/imports/{id}/seal` accepts an empty JSON object.
   The host verifies complete source coverage and profile fingerprints, freezes
   the sources, then starts inspection and publication. An incomplete or changed
   archive cannot be sealed.
4. `GET /api/v1/game-assets/imports/{id}` returns status and upload receipts.
   `GET /api/v1/game-assets/imports/{id}/events` streams progress through SSE.
   Receiving status contains `upload.part_size`, byte counters, `sealed` and
   `sources`; each source includes its name, size and accepted parts with byte
   positions, sizes and SHA-256 digests. A GET never seals an unfinished upload.

`sealed` records acceptance of the seal command; it is not proof that every durable
part is still available after an interruption. When `requires_upload` is true,
repair the missing parts according to the returned receipts and seal again.

Closing the wizard detaches the browser without cancelling a durable server job.
The explicit **Cancel import** action sends
`POST /api/v1/game-assets/imports/{id}/cancel` with exactly `{}`. It requires the
same current administrator, owner and browser CSRF authorization as upload/seal.
The operation itself is the stable command identity; repeated cancellation never
creates another import or reopens a stopped one. Every import receipt includes
`can_cancel`. It is true during receiving, local copying, sealing, inspection
and extraction, and false after a durable publication boundary or a terminal
state. A stop returns the canonical receipt with HTTP 200. Active workers enter
`cancelling`; continue observing SSE until `cancelled`. Individual trusted codec
calls are cooperative checkpoints, so a call already decoding a frame may finish
before cancellation is acknowledged. Ready/failed/cancelled commands return the
current receipt without a hidden retry. An active final publication rejects a
late stop with HTTP 409 and code `publication_started`; keep observing that job.

The host persists cancellation before acknowledging it, prevents stale worker
progress from replacing it, rejects even duplicate upload parts and seal/begin
replays after it, and never restarts stopped imports after a process restart.
Only after both native and local-copy workers have stopped does it remove that
operation's private parts, assembled inputs, workspace and staging directories.
Its journal remains as the durable cancellation receipt. Installed games,
existing projects and user edits are never deleted. An empty draft already
created before extraction may remain for the user to remove explicitly.

On reopening a receiving import, reselect the same source files and compare the
local SHA-256 of every previously accepted part before skipping it. Matching
names and sizes alone are insufficient: a source profile may intentionally omit
a whole-file fingerprint. Upload only missing parts, then seal the same operation.
Retries after a lost response preserve the original ID and use authoritative
server receipts. After sealing, the original inputs retain the verified evidence.

## Provenance and export

Each workspace retains its canonical profile snapshot, original archive hashes,
member identities/hashes, exact codec versions and frame/document paths. Native
export uses a frozen set of editor revisions and approved image localizations.
Untranslated resources retain the originals. Changing a pinned codec version,
the source archive or source dialogue prevents publication. Export is prepared
in a separate directory; originals and the installed game are never overwritten.
The host reopens rebuilt archives and verifies changed and unchanged members.

An unset target (`None`) retains the original text. A deliberate empty target
(`""`) removes visible text. Some native parsers, including CST, omit that empty
text from their extracted unit list while preserving the original script record,
speaker positions and controls. The host records exact `empty_unit_keys` from its
frozen editor revisions and includes them in the export snapshot digest. Native
verification permits missing units only from that attested set; every other unit's
identity, order in the list, speaker and gender must remain unchanged. A surviving
unit declared empty must actually contain an empty target or source. This evidence
is produced internally, and cannot be supplied through public export requests.

The project transfer ZIP and native game archives have distinct purposes.
Downloading `scene.int` / `image.int` yields actual encrypted KIF files with
native CST/HG3 members, not renamed JSON/PNG files.

## Author tests

The public `scriptneko.sdk.testing.exercise` harness accepts archive and image
fixtures in addition to existing format fixtures. See its typed fixture
parameters and `tests/test_game_asset_sdk.py` for executable examples. Tests are
offline and must use small licensed/synthetic assets, never ship game data in
a plugin or the repository. Validate no-op byte identity, text length changes,
PNG pixel roundtrips, untouched members, malformed inputs, budget exhaustion,
cancellation, disabled plugins and version conflicts. Certify an edition by
running exported assets in the game and checking fonts, glyphs and layout.

Reference implementation: [CatSystem2](../v3/NATIVE_ENGINE_IMPLEMENTATION_PLAN.md).
Another engine implementation is [AdvHD / WillPlus](../v3/ADVHD_IMPLEMENTATION_PLAN.md):
ARC v2, versioned WS2 grammars and native PNG/PNAP reconstruction use the same
host contracts without game-specific branches in application services.
[KiriKiri / KAGEX](../v3/KIRIKIRI_IMPLEMENTATION_PLAN.md) adds native XP3, versioned
PSB3 SCN, TLG5/TLG6 and layered PIMG through the same contracts. Its Steam
profile and documentation distinguish file reconstruction from runtime
acceptance of modified publisher-signed archives.
[NekoNyan Unity](../v3/NATIVE_ENGINE_IMPLEMENTATION_PLAN.md) adds the PRead DAT format and
versioned BS5, subtitle and definition adapters. Its Aokana Steam profile retains
observed patch precedence with explicit rules; BGI/Ethornell editions are separate
formats. PNG/WebP views use the public shared raster helper above.
[Ren'Py](../v3/RENPY_IMPLEMENTATION_PLAN.md) adds RPA 2/3, a native loose-file adapter
and inert occurrence-local RPYC editing. Its fingerprinted Katawa Shoujo
profiles retain the English or existing Polish language slot. Reviewed RPC2
variants for supplied Ren'Py 7.3.5, 8.2.1 and 8.3.7 editions atomically update
matching text in both compiled slots, including typed literal UI. RPA indexes
retain their source pickle protocol/framing policy. Serialized globals/reducers
are never executed. Another game/runtime needs its own reviewed AST/UI variant.
Host orchestration has separate generic conformance tests under
`tests/test_game_asset_workspace.py`. Plugin Python is trusted installed code;
bounded streams and manifest permissions are not a Python sandbox. External
tools need a separately constrained worker, not arbitrary recipe commands.

Further independent providers demonstrate [SiglusEngine](SIGLUS.md),
[Artemis](ARTEMIS.md), [BGI/Ethornell](BGI.md) and [LUCA/PROTOTYPE](LUCA.md).
LUCA supplies an entire coupled SCRIPT.PAK through `SingleFileArchiveCodec`
to one format adapter: this keeps cross-scene relocation inside an atomic
document rather than silently modifying another unselected member. Other
engines keep occurrence-local copy-on-write string tables or immutable native
speaker context when editable display names change. None require a host
engine switch, a second API, or executing game-provided code.

## Native PNG16 views (SDK 2.15)

`RasterImageCodec` and `decode_png_rgba` support noninterlaced RGB16/RGBA16
with explicit PNG configuration. Host frames are RGBA8 high-byte views. An
unchanged native sample retains all its low bits, including hidden RGB/alpha;
editing an 8-bit channel `v` writes the 16-bit value `v * 257`. Exact no-op
returns the original native file. RGB16 full-precision `tRNS` is preserved
while representable; alpha edits/key collisions may promote to RGBA16 without
quantizing the remaining RGB channels. Native output remains PNG16.

The expanded 16-bit scanline stream, including per-row filter bytes, must fit
the existing 256 MiB raster-view budget before allocation. Pixel, compressed
input/output and host-frame budgets remain unchanged. Stable spatial tiles,
metadata safe-copy rules and trailers use the same shared raster contract.
Grayscale16 and Adam7 PNG16 fail explicitly until independently verified.
Declare `min_sdk: "2.15.0"` when your profile requires this functionality;
ordinary PNG8/JPEG/WebP/BMP consumers need not raise their minimum SDK.

## Parallel image decoding

Image codecs may expose `parallel_decode = True` only when independent calls to
`decode()` are safe concurrently. The default is `False`. The host limits this
opt-in path to four workers and 128 MiB of raw member buffers, retains archive
read/manifest order and waits for worker shutdown before cleaning staging.
`encode()` remains serial. Image documents have a 64-million-pixel aggregate
budget. Codecs must additionally enforce their own decompression bounds.

## Native delivery bundle

`GET /api/v1/projects/{project_id}/game-assets/exports/{operation_id}/bundle`
downloads a ready native delivery as ZIP64/ZIP_STORED. Each entry has the exact
relative output name and native bytes from the immutable receipt. No project
manifest or extracted substitute for a native archive is added. The existing
`.../files/{name}` route still downloads one verified output.

Bundle preparation checks active administrator/project access and operation
ownership, reserves disk space, bounds file count/total bytes/ZIP overhead,
validates portable names and streams each source through SHA-256 and size
checks into a bounded temporary spool. Publication rechecks authorization;
failure and response close release the spool. Requests never return bytes from
an incomplete or modified delivery, and do not execute codecs again. A native
bundle is distinct from a ScriptNeko project import/export package.

## Portable project ZIPs

Project package format 4 carries native baselines as a host-owned participant.
Plugins must not encode original archives as base64 or persist local import
receipt IDs in their own extension payloads. The package records the canonical
workspace/profile, content-addressed original archive bytes and document/frame
lineage. Existing graphics blobs carry source PNG bytes without a second cache.
On restore, graphic/source-version IDs are remapped and the importing host creates
a fresh ready native receipt. Codecs do not run during ZIP preview or restore;
the exact pinned versions are needed only for native editing/export. Missing
native payloads, mismatched source evidence or unknown package formats fail
explicitly. See [the complete transfer contract](PROJECT_PACKAGES.md).


## Loose native files and source budgets (SDK 2.12)

Import `SingleFileArchiveCodec` from `scriptneko.sdk` and register it with your
plugin's codec identity. Its configuration is exactly `{"member_name":"story.ks"}`.
It exposes one native member with key `"0"`; rebuild writes the native bytes
directly, without inventing a container. Sources and replacements are bounded,
state is bound to the codec/version/config and SHA-256, and an unchanged export
is byte-exact. Use this helper for loose scripts, localization tables and images.
RenPy, Tyrano and VN Maker do not need private copies of this algorithm.

SDK 2.12 introduced a 4096-source budget; SDK 2.21 increases
`MAX_GAME_SOURCES` to 8192. A complete profile snapshot is limited to 16 MiB;
selected native input bytes remain limited to 16 GiB and 100000 members. The
64 MiB upload-plan envelope allows JSON escaping of 8192 long paths, without
raising the 8 MiB binary-part limit or the global transport ceiling. Saved native
wizard metadata has its own 32 MiB allowance; ordinary extension drafts still
have a 256 KiB individual and 1 MiB combined budget.

The folder picker strips only the selected root directory and matches exact,
case-sensitive POSIX paths listed by the profile. Other files are ignored before
reading their contents. Choose the root documented by your profile. Basename
matching is reserved for explicit manual file selection; a directory never uses
it. Native exports retain the same relative paths. A ZIP transports a project or
multiple downloads, and is not a replacement native format.

The public raster helper additionally supports explicit `{"format":"bmp"}`.
Windows DIB variants and supported bit layouts preserve their native metadata,
padding, palette, masks and unused bits. Unsupported compression or pixels that
cannot be exactly represented fail explicitly. No-op remains byte-exact.


## Large source sets (SDK 2.21)

`MAX_GAME_SOURCES = 8192` counts physical files, including every `NativeFile`
in a package and each independent `GameSource`. A profile exceeding the former
4096-file budget requires `min_sdk: "2.21.0"` in its executable plugin or
data-only package. The loader rejects a lower declaration before registration.
Existing smaller profiles retain their documented SDK floors.

The profile snapshot still has a 16 MiB serialized budget. Native inputs still
have a 16 GiB combined budget and at most 100000 logical members. Frame counts,
pixel limits and per-image budgets do not increase. Folder selection, resumable
upload declarations, workspace import, recovery and export share the source
count. Upload-plan JSON may occupy 64 MiB within the existing global 64 MiB
transport ceiling; binary chunks remain 8 MiB. Native wizard drafts have a
32 MiB allowance plus the unchanged 1 MiB total for other extension drafts
(256 KiB each).

Browser and local application plans permit 8192 files with a 32 MiB manifest
or transaction journal. Standalone patch runtime 1.4 uses the same bounds.
Additional patch files retain their separate 4096-file upload limit; native
outputs plus additional destinations must together fit 8192. Checksums, portable
paths, collision checks, original backups and cancellation rules are unchanged.
This expands host capacity; a codec must still qualify each native format and
prove its own import and rebuild behavior.

## Multi-file native packages (PackageCodec API 2 / SDK 2.16)

Use a `GamePackage` for a format whose index, storage files and manifests must be
read and rebuilt together. Independent archives remain `GameSource` values.
A profile's `sources` contains these two distinct native container types. The
public profile schema has an explicit `package` reference and `files` array for
a group. SDK 2.26 allows a one-file group when an archive needs the native
locale context. Include its sole file in the `files` array and use the same source
name as the package primary `name`. Declare `min_sdk: "2.26.0"` for a profile
containing such a group and for a codec that requires this host support.

```python
from scriptneko.sdk import CodecRef, GameAssetRule, GamePackage, NativeFile

package = GamePackage(
    name="package/index.bin",
    archive=CodecRef("myengine:package", "1.0.0", {"variant": "edition-v1"}),
    files=(NativeFile("package/index.bin", "a" * 64),
           NativeFile("package/storage.bin", "b" * 64)),
    rules=(GameAssetRule("*.story", "dialogue", CodecRef("myengine:story", "1.0.0")),),
)
```

The primary `name` must be one of the required physical files and identifies the
logical member namespace. Fingerprint every file that identifies a verified
edition. Physical names across all groups and independent archives share the
8192-file limit and portable collision/path validation. Selecting any file in a
group requires selecting the entire group, before reading input bytes or
creating an import operation. Selecting a subset of independent archives remains
valid.

Register a `PackageCodec` using `context.register_package_codec(codec)`, declare
`package_codecs` in the manifest's capability list and identity array, and set
`min_sdk: "2.16.0"`. Profiles containing groups also require SDK 2.16. A codec
has `api_version=PACKAGE_CODEC_API_VERSION` (2), a namespaced `codec_id`, a pinned
semantic `version`, and boolean `can_write`. Optional pure synchronous
`validate_config` runs before I/O. All four callbacks below are required, with a
required keyword-only `context`:

- `validate_context(config, *, context: NativePackageContext) -> None`
- `inspect(sources, config, *, context: NativePackageContext) -> ArchiveIndex`
- `read_member(sources, index, member_key, output, config, *, context: NativePackageContext) -> None`
- `rebuild(sources, index, replacements, outputs, config, *, context: NativePackageContext) -> None`

Import `NativePackageContext`, `native_context_from_dict`, `native_context_to_dict`
and `PACKAGE_CODEC_API_VERSION` from `scriptneko.sdk`. The frozen context requires
explicit canonical `source_locale` and `target_locale`, each bounded to 128 ASCII
bytes. Its sole JSON shape contains exactly these two keys. No defaults, tag
normalization during deserialization, base-language fallback or ambient project
lookup is allowed. A codec may reject an unsupported pair in `validate_context`;
this callback must not access files or streams. The host calls it before allocating
an upload or reading source bytes. Catalog availability remains independent of the
selected languages. A snapshot must bind an independent immutable copy of the
exact pair and reject another pair before source I/O, including no-op operations.
ArchiveCodec, ImageCodec and Format API remain version 1.

The [SONORO plugin](../v3/SONORO_IMPLEMENTATION_PLAN.md) is a complete API 2 example:
one edition, explicit language slots, coupled scene/grammar and UI documents,
shared physical PNG identities and reconstruction of all native files. It
rejects protected voice-reference target slots before upload. Its internal
carriers never replace native game files in the delivery.

The [Softpal plugin](../v3/SOFTPAL_IMPLEMENTATION_PLAN.md) demonstrates an API 2
dependency graph across 18 PAC files. Its three native scenario dependencies
form one operand-local document; native seen-history IDs remain stable. Each
PGD has one full-canvas RGBA projection. When a base changes, the package
rebuilds dependent native deltas to preserve every unselected view. Logical
identity excludes compression, depth and delta rectangles that can change
during reconstruction. Covered native files never reappear as opaque aliases.
Selected changes are validated and spooled before output, with publication
and rollback owned by the host. The [acceptance plan](../v3/SOFTPAL_IMPLEMENTATION_PLAN.md)
separates complete corpus, targeted cache changes, normal host and runtime.

The [Silky/Azurite plugin](../v3/SILKY_AZURITE_IMPLEMENTATION_PLAN.md) is an API 2 example
with seven physical ARC files and one-to-one native logical resources. Source
fingerprints belong to the edition profile; the package can re-inspect its own
legitimate rebuilt files. Archive-wide compression is explicit configuration,
including members whose packed and decoded sizes happen to match. A typed MES
writer relocates every declared address while preserving technical operands.
AKB views use native alpha/background semantics verified against the supplied
edition, rather than assuming the reference reader's preview is authoritative.
Package replacements must equal the canonical result of the approved native
text/image writer; opaque technical members cannot be modified. A bounded cache
retains only immutable metadata and respects active admission budgets. See its
[complete native and normal-host acceptance](../v3/SILKY_AZURITE_IMPLEMENTATION_PLAN.md).

Every current native workspace uses schema 2 and contains `native_context`, also
for independent archives and image-only projects. Import intent, workspace and
project languages must agree on import/resume, capture and export publication.
Export reads the original context from the workspace. Project language settings
cannot relabel an imported game. Use a new import for another pair.

PackageCodec API 1 and workspace schema 1 are not runtime alternatives. Use the
explicit offline migration tool described in [native context migration](NATIVE_CONTEXT_MIGRATION.md)
with proof of the original intent; missing proof requires a new import. Completed
operation receipts, existing deliveries and old project ZIPs are never rewritten.
`scriptneko.sdk.testing.exercise` accepts package fixtures as exactly
`(identity, source_bytes_by_name, config, context, replacement_bytes_by_key)` in
its `packages` argument. It validates no-op, changed members and all physical files.

`sources` and `outputs` are immutable mappings from exact physical names to
host-owned seekable streams. Every rebuild output is required and starts empty;
its keys equal the input keys. The registry enforces distinct streams, bounded
reads/writes and a shared 16 GiB output budget, including file growth through
`truncate`. Replacements use the same stable member keys and 256 MiB bound as
an independent archive. The codec receives no paths, file descriptors, input
root or permission to locate a neighboring file. State belongs to its native
snapshot and must be validated by the codec, including relevant input hashes.

The host copies all originals into immutable baselines, stores a canonical
profile/workspace snapshot and uses ordinary dialogue recipes and graphics.
Before publication, changed packages are reopened and every member's identity
and bytes are verified. Changes may update native index offsets, compression,
checksums and manifests; unrelated member bytes must remain exact. All output
files are staged and published together. Missing inputs, failed checksums,
wrong member identities, decoder errors or cancellation leave no partial
export. No-op export copies the original physical files byte for byte. ZIP
project transfer includes every group input and restores the same lineage;
preview/restore does not execute codec code.

Portable examples and failure tests are in `tests/test_game_asset_packages.py`.
Runtime acceptance of a rebuilt game remains separate from structural and
application roundtrip acceptance.

## Compact native upload acknowledgments

The canonical `PUT .../sources/{source_name}/parts/{position}` response confirms
one durably committed part: `import_id`, `kind`, `state`, `revision`, and `part`
with `source_name`, `position`, `size`, `sha256`. It does not rescan or return
all other sources. Clients validate all five part/operation identities and update
local progress only after a valid acknowledgment. An uncertain request is
replayed with the same immutable operation/source/offset/hash.

Begin, status, seal and SSE still return the complete authoritative snapshot.
Resume rechecks prior part hashes; seal verifies every byte, assembles all inputs
and checks edition fingerprints before creating a project. Missing or corrupted
parts require repair. This avoids quadratic filesystem work without weakening
intake validation. The OpenAPI `NativePartReceipt` is the only PUT response
shape; there is no old-response fallback.

The native upload manifest also requires explicit canonical `source_locale`
and `target_locale` tags. They are part of the immutable operation intent;
reusing an operation with another pair is a conflict. Every full import
snapshot returns that frozen pair, even before a project exists. The wizard
collects it in the first step for both manual and AI workflows, and source
graphics are published in that language from their first version. There is no
implicit EN/PL native-import fallback. Changing the pair requires a new import
operation rather than relabeling already published source versions.

## Selecting dialogue and graphics

Native import accepts `import_kinds`: `['dialogue']`, `['image']`, or
`['dialogue','image']`, in that order. The wizard always sends an explicit
selection. API and workspace callers that omit this new option select both
(`None` is also the workspace function's usual default). The HTTP API rejects
explicit null; both boundaries reject an empty list, duplicate, unknown kind or
reversed order. The accepted operation always records an explicit canonical list.

The selection controls the editable projection. All selected physical archive
or package files are retained as immutable originals. Unselected members become
passthrough: importing dialogue alone does not read/decode image members or
require their image adapter; importing graphics alone does not parse dialogue
members or create dialogue recipes/documents. Archive/package indexing and
edition fingerprint validation still cover the complete selected native input.
Engine codecs do not need new API branches or a changed language context.

`inspect_sources(..., import_kinds=[...])` reports selected editable counts and
includes the frozen list in its public result. `create_workspace` accepts the
same option. Workspace version 2 remains the current format: its `assets` list
contains precisely the editable projection, while `sources` retains originals.
Export permits replacements only for those published assets. It preserves all
other archive members and independently verifies them after rebuilding a
changed container; no-op output remains byte-identical to every input file.

Begin/status/seal/project status/SSE return the operation's `import_kinds`.
Retrying an operation ID with a different list is a conflict. Scope also enters
the export revision witness and portable project native envelope. Restoring a
project ZIP preserves it without invoking any native codecs. Graphics-only
readiness requires an actual completed image publication with zero dialogue
assets; a client flag alone cannot bypass normal project validation.

At host startup, historical native import jobs are explicitly and idempotently
upgraded to both kinds, matching their historical behavior. Only job metadata
is changed; originals, workspace, pinned profile and publication remain intact.
Malformed records stay unavailable for inspection rather than acquiring a
guessed scope. A historical unfinished export that already froze its older
witness can require a new export operation; previously completed deliveries
remain immutable and downloadable.

Focused evidence is in `tests/test_native_import_scope.py` and the selected
scope ZIP roundtrip case in `tests/test_native_game_asset_packages.py`.

## Inert JSON spans (SDK 2.13)

`JsonNode`, `parse_json_spans`, `json_field` and `json_literal` are public SDK
helpers for native data formats that must retain unknown fields and whitespace.
They parse strict inert JSON only, with immutable object/array nodes, duplicate
key rejection and byte/depth/node budgets. Numbers stay native numeric tokens;
no JavaScript evaluation or floating-point reserialization occurs. Node spans
are character offsets in the supplied text. A wrapper, compression/encryption,
allowed localization schema, stable unit identity and native writer remain the
plugin's responsibility. VN Maker and SakanaGL share this parser instead of
importing each other's private modules.

## Descriptive profile catalog (SDK 2.19)

The administration catalog must not import hundreds of codec implementations to
show game names. A plugin declaring `game_profiles` can add
`"game_profile_catalog": "profile-catalog.json"` and `"min_sdk": "2.19.0"` to its
manifest. The path is relative to that plugin, uses POSIX separators, and must
refer to an ordinary UTF-8 JSON file inside the plugin directory. Symlinks,
reparse points, traversal, duplicate object keys, invalid fields, mismatched or
duplicate profile IDs and indexes exceeding 8 MiB are rejected. The IDs must
match the manifest's complete `game_profiles` set exactly.

The file follows [game-profile-catalog.schema.json](../../schemas/game-profile-catalog.schema.json):

```json
{
  "schema_version": 1,
  "profiles": [
    {
      "profile_id": "example:edition",
      "version": "1.0.0",
      "name": "Example game",
      "engine": "Example engine",
      "edition": "Example edition",
      "vndb_id": "v123",
      "platform": "pc",
      "distribution": "steam"
    }
  ]
}
```

This is a generated descriptive index, not a second recipe or a registration
mechanism. It contains no source hashes, paths to installed games, codec
configuration or recipe sources. Detection and import continue to use the
canonical registered `GameProfile`; editing the catalog cannot add support for
a game or bypass source verification. A missing index leaves profiles visibly
unindexed by ID; an invalid index gives a safe unavailable diagnostic. Neither
case triggers plugin initialization as a fallback.

SDK 2.20 `GameProfile(..., vndb_id="v123")` optionally pins a canonical VNDB
game ID and requires the plugin's `min_sdk: "2.20.0"`.
Use `v` followed by a nonzero ASCII integer (`v123`); omit the field when
unknown. URLs, bare numbers, leading zeroes and whitespace are rejected.
This is part of the registered profile, not an editable catalog label:
`profile_to_dict()` includes it only when present, and the ordinary immutable
snapshot and import/export identity checks bind it. Profiles without an ID
retain their existing canonical snapshots. Changing the ID requires publishing
an updated profile version. The generated catalog copies and checks this field
against registration; profile details and wizard payloads use the canonical ID.
The ID alone performs no network request or import. VNDB Companion fetches
metadata through the user's explicit action and retains its existing review
flow for applying metadata. It does not authorize uploading game files or assets.
The wizard publishes the selected ID/version and optional `vndb_id` as
`gameProfile` in its existing `wizard:project-changed` event. VNDB Companion
uses this only to prefill an empty input; the user chooses **Download data**
to fetch metadata. Saved VNDB selections and manual input take precedence.

Optional `platform` and `distribution` are authored display metadata for this
exact profile ID and version. Platform values: `pc`, `windows`, `linux`,
`macos`, `android`, `ios`, `console`, `other`, `unknown`. Distribution values:
`steam`, `gog`, `epic`, `microsoft_store`, `itch_io`, `retail`, `standalone`,
`other`, `unknown`. Use `unknown` or omit a field if the edition's origin is
unverified. PC is a platform, not a store. A demo is not evidence of standalone
distribution; finding a game in Steam is not proof that a recipe also supports
its GOG build. These labels never select codecs, authorize import, relax source
hashes or change a canonical `profile_to_dict()` snapshot/fingerprint.

The settings catalog displays and searches the labels without loading engine
code. Profile details and the project wizard join labels only when both ID and
version match the registered profile. Missing, invalid or stale metadata is
shown as unknown. `--write` retains validated labels only for unchanged ID and
version; changing either drops labels until the author verifies them anew.
`--check` validates labels against the catalog schema and checks the five core
header fields and optional `vndb_id` against actual registrations. Changing recipe headers cannot be
hidden by adding descriptive metadata.

After changing profile registrations, run:

```powershell
.venv/Scripts/python.exe tools/game_profile_catalogs.py --write
.venv/Scripts/python.exe tools/game_profile_catalogs.py --check
```

Use repeated `--plugin example` flags to limit either command. The generator is
explicit developer tooling for trusted plugins: it creates an isolated manager
with empty configuration and temporary plugin state, calls `manager.load()` to
obtain the actual registered headers, then performs cleanup. It never calls
providers, `operation()`, startup callbacks or reads installed games. Do not run
it in the web request/startup path or against untrusted Python. The runtime
reader only reads manifest metadata and the bounded inert index. The bundled
catalog parity test checks every profile, including those built dynamically by
registration code.

## Data-only game profile packages (SDK 2.20)

A separately installable profile package declares `game_profiles_file` and
`min_sdk: "2.20.0"`. The host loads its JSON through the existing
`profile_from_dict()` and `PluginContext.register_game_profile()` contracts.
Engine codecs remain in their own code plugin. A minimal manifest is:

```json
{
  "id": "example_profiles",
  "name": "Example game profiles",
  "version": "1.0.0",
  "api_version": 2,
  "min_sdk": "2.20.0",
  "capabilities": ["game_profiles"],
  "game_profiles": ["example_profiles:edition"],
  "game_profiles_file": "profiles.json"
}
```

`profiles.json` follows
[game-profile-bundle.schema.json](../../schemas/game-profile-bundle.schema.json):

```json
{
  "schema_version": 1,
  "profiles": [
    {
      "profile_id": "example_profiles:edition",
      "version": "1.0.0",
      "name": "Example game",
      "engine": "Example engine",
      "edition": "Verified edition",
      "sources": [
        {
          "name": "scene.bin",
          "archive": {"codec_id": "example_engine:archive", "version": "1.0.0"},
          "rules": [{"pattern": "*", "kind": "passthrough"}]
        }
      ]
    }
  ]
}
```

Each array item is an ordinary canonical game profile. IDs must be unique,
owned by the profile package namespace and exactly match its declared
`game_profiles`. Codec references may point to the separate engine namespace;
their existing identity/version/configuration preflight remains authoritative.
A missing, disabled, failing or mismatched engine leaves the profile unavailable
for native work without changing its pinned recipe or installing dependencies.

The file is strict UTF-8 JSON, bounded to 16 MiB and 100000 profiles. Duplicate
object keys, non-finite numbers, unknown fields, invalid profile shapes, unsafe
relative paths, symlinks and reparse points are rejected. The same pinned file
handle is measured and read. Discovery and ZIP inspection validate the bundle
before publishing declarations; setup validates it again before registering
any profile. No Python file is required or imported. The package cannot declare
an `entrypoint`, services, actions, UI, Python dependencies, settings, state
versions, formats or codec registrations, even with empty values.

The existing ZIP review/install flow installs the package disabled, including
when its manifest requests a default enabled state. Once explicitly enabled,
its profiles join the ordinary lazy registry. The host creates no plugin state
database or service context for a data-only package. Native job snapshots and
lineage checks use the same canonical profiles as code-backed registrations.

New workspace manifests retain the user's explicit `import_kinds` selection,
even when the selected archives contain no editable members of one kind.
Preflight checks that declared scope rather than inferring it from asset counts.
For older API-2 manifests, an absent field retains the historical full scope.
Import binding verifies the scope against the frozen job intent before export;
editing a manifest cannot silently narrow required codec checks.

Without a `game_profile_catalog`, the inert administration catalog derives
headers directly from this canonical data. An optional descriptive catalog can
still provide exact-version platform/distribution labels. The catalog generator
validates bundles without requiring a duplicate header file. No additional
profile model, executable recipe or automatic network fetch is introduced.
