# Engine codecs and game profiles

[Manual index](../README.md) · [Plugin author guide](plugin-sdk.md) · [Game plugin tutorial](game-plugin-tutorial.md)

Game support uses independently implemented engine codecs and edition-specific
profiles. The host owns import/export, progress, permissions and patch creation.

For a runnable starting point, follow [Build an engine plugin and a game
profile](game-plugin-tutorial.md). It uses an invented format and verifies
imported units, one edit, a native rebuild and two installable packages.

## Separate reusable code from edition data

**Where will this profile live?**

- **In the application source.** [Organize the bundled profile](#organize-bundled-profiles-by-game), [rebuild and check the discovery index](#make-a-bundled-edition-discoverable), then try a matching and a different folder in a fresh installation. Check the detected edition before starting import.
- **In a separately installed ZIP.** Use a clean host, install both packages and enable the engine before the profile. Test [the private profile workflow](game-plugin-tutorial.md#verify-the-host-workflow). If detection offers no match, select the profile in **Expert mode**. Do not edit the bundled index on the receiving computer.

| Component | Contains |
| --- | --- |
| Engine plugin | Independently implemented archive, text, image or package codecs |
| Parser variant | Explicit, versioned differences in commands, offsets, encoding or texture layout |
| Profile package | JSON source inventory, resource rules, edition fingerprints, pinned codec versions/config |
| Host | Import/export jobs, originals, permissions, progress, cancellation, game application and patching |

A canonical profile can include an optional VNDB ID for metadata suggestions;
it is not a file fingerprint. Platform and distribution labels belong to the
optional `game_profile_catalog` metadata, separately from the canonical recipe.
Several games can use the same engine while requiring different parser variants.
Never guess a new variant simply because the extension is `.cst` or `.hg3`.

For ordinary loose PNG/JPEG/BMP/WebP files, a reusable resource provider can
register the public SDK single-file and raster primitives. The optional
`resource_loose_raster` provider follows this route. An edition profile still
pins each physical source and its exact native format. This does not establish
support for the game's compiled scripts, proprietary textures or runtime.

Data-only profiles use `game_profiles_file` under SDK 2.20+. Profiles with more
than 4096 physical sources require SDK 2.21 and remain bounded by **8192 sources**,
**16 MiB profile metadata** and **16 GiB source data**. More restrictive codec,
image, member-count and memory limits still apply. The entire
[profile bundle](../../../schemas/game-profile-bundle.schema.json) must fit
in 16 MiB of UTF-8 JSON, including whitespace. Its `schema_version` is 1.
Declare each [profile](../../../schemas/game-profile-v1.schema.json) ID exactly
once and include precisely the same IDs in the manifest's `game_profiles`.

## Organize bundled profiles by game

Keep one folder per game under `plugins/games/`. For a Steam title, use
`steam-<AppID>-<short-title>` with lowercase letters, digits and hyphens.
Use `vndb-v<number>-<short-title>` when there is no Steam ID, or
`local-<short-title>` when neither ID is known. A Steam ID identifies the
title. It does not replace edition checks or prove the origin of a build.

For example, these Eliza packages can be enabled independently.

```text
plugins/games/steam-716500-eliza/
  chapter-menu/
  dialogues/
  held-voice/
  localization/
    plugin.json
    profiles.json
    profile-catalog.json
    README.md
    LICENSE
  localized-fonts/
  residual-combined/
  ui-localization/
  windows-shell/
```

Each part folder contains a complete data package. Use lowercase letters
and digits, with single hyphens between words. The manifest must use an ID
starting with `profile_` and declare only `game_profiles` as a capability. Group a package covering several titles
under `shared-<series>` once. Keep executable codecs in `plugins/engines/<plugin-id>/`.
Do not add an extra directory level or use a local library name as an ID.

The manifest owns the stable provider ID, for example
`profile_eliza_localization`. Keep that ID and each recipe suffix unchanged
when moving files. Tools resolve the package by its ID. Distribute each ZIP
with the provider ID as the only root folder. The writable plugin directory
continues to accept the flat ZIP layout shown in the tutorial.

## Make a bundled edition discoverable

The game catalog and the folder lookup index serve different purposes. The catalog supplies names, stores and editions for people searching the list. The lookup index narrows candidates by source filename before the wizard checks fingerprints. Only the trusted checkout supplies that index.

1. For a profile intended for the bundled collection, put its data package in the game group above. Pin the exact source names and SHA-256 values, including each physical file in a package. Check that the providers declare every referenced codec.
2. In your development checkout, rebuild the index with `uv run --locked --extra game-assets python tools/build_folder_discovery.py`. Review the changes to `src/scriptneko/game_assets/folder_discovery.json` alongside the provider and profile changes.
3. Run `uv run --locked --extra game-assets python tools/build_folder_discovery.py --check`. The index includes provider paths, file hashes and dependencies. A code change in a pinned helper can make it stale even when no profile JSON changed.
4. Test single and multiple candidate folders, an altered file and a deliberately disabled dependency. Only a confirmed, eligible edition should trigger installation-wide activation. The import still validates the received source data independently.

A privately installed ZIP is outside this generated index. Enable its providers and profile, then select it through **Expert mode → Use a game profile** if needed. Keep this manual path working for third-party packages. A read-only recipe should never be offered as a verified rebuild path.

See the [folder and library contracts](../reference/api.md#recognize-a-game-and-start-an-import) for the different identifiers accepted by the server.

## Restrict the dialogue source language

SDK 2.24 lets a game profile declare an optional `source_locales` array, for
example `"source_locales": ["ru"]`. Declare `min_sdk: "2.24.0"` when using
it. Use 1–64 unique canonical tags of up to 128 characters each. For a selected scope with
dialogue rules, the host rejects any other project source locale before native
input is read or an upload operation is created; it checks the frozen profile
and scope again during export and portable restore. This profile-level rule
does not restrict an image-only scope; a package codec may independently impose
its own language requirements. Omit the field for legacy unrestricted behavior.

This declaration describes the source text; it does not create or activate a
target-language branch in the game. A multi-language edition needs an explicit
branch selection and a separately qualified writer for the intended runtime.

## Cancellation for long-running document formats

A format must retain its ordinary `parse(raw, config)` and
`render(document, translations, config)` methods. It may also implement
`parse_with_cancellation(raw, config, cancellation)` and
`render_with_cancellation(document, translations, config, cancellation)`;
call `cancellation.check()` during long operations and stop when it raises.
Native import and export forward cancellation when the host has a token.
Calls without one continue to use the ordinary methods. Once the host starts
its durable publication phase, that phase is no longer cancellable.

The isolated large RPYC format requires `min_sdk: "2.25.0"` for the host's
original-based replacement integrity check. Its limits and supported variants
are described in the engine package; the requirement applies to packages that
depend on that format.

### Test cancellation as a separate outcome

Exercise cancellation once during a long scan and once during export preparation using a synthetic file. Confirm that the worker stops, temporary work is released and no partially rebuilt output is offered. A client seeing `cancelling` must continue observing the operation. Only `cancelled` confirms that work stopped. A cancellation that arrives after durable publication begins cannot reverse that publication. Keep the receipt and inspect the final result.

## Optional archive batch reads

SDK 2.23 provides `ArchiveBatchCodec` and `ARCHIVE_BATCH_API_VERSION = 1`.
Importing these new symbols or requiring the batch-capable host needs
`min_sdk: "2.23.0"`. A provider using literal integer `batch_read_api_version = 1`
and the required `read_member` fallback can retain an older minimum if every
other capability it uses is available there. Implement the optional synchronous
method only with this exact opt-in metadata:

```python
def read_members(self, source, index, member_keys, open_output, config):
    # Capture and validate private native/index/config authority first.
    for key in member_keys:
        with open_output(key) as output:
            # Stream this member's checked bytes to this bounded writer.
            ...
    # Complete source/body/public-state closure before returning None.
```

The existing `read_member` remains required and is the fallback for older
codecs. Archive/image API 1 and package API 2 do not change. Invalid batch metadata
or callbacks are errors; the host does not retry a failed batch through fallback.

A batch is one explicitly bounded freshness transaction. Capture all private
native metadata, full typed public index/lookup/config authority, and requested
body checksums before the first output callback. Verify bytes while emitting
them and close complete requested-body and metadata/public-state evidence after
the last callback. For mutable streams, a prehash/output/final-digest design
avoids trusting bodies changed by an earlier or later consumer. Stream identity,
mtime, inode or cache hits do not authorize skipping these checks. Failure or
cancellation aborts the transaction; incomplete closure cannot imply success.

Use each output factory once in exact requested order. It yields one bounded
exact-size writer; nested, incomplete, reused or escaped contexts and retained
writers are rejected. The host capacity callback runs before buffer allocation,
then its consumer receives stable member identity/name/size and immutable bytes.
Callbacks must finish synchronously and return `None`; they must not publish
results before the complete batch returns successfully. The host retains staged
publication, cancellation, decode-queue, image/frame and manifest budgets.

Changed export still verifies every public native member, including opaque
unselected entries. Batching amortizes metadata reads; it does not remove native
checksum validation, exact rebuild checks or source/version fingerprints.

## Development process

Try to build a profile from resources you can lawfully read without breaking
encryption or bypassing controls. Check each independent source. Ordinary
compression does not disqualify an archive. If a format or protection layer
remains unclear, preserve that part and test the accessible resources separately.
For mixed XP3 archives, an unmarked entry alone does not establish safe access.
Keep protection flags and signatures intact and respect the SDK's rejection
of protected containers. Label any uncovered dialogue, artwork or speaker links.

1. Record independently obtained format facts, references, their licenses and
   whether a transform is compression, encoding, integrity protection or DRM.
2. Identify an exact edition and representative source types. Keep original game
   bytes private and outside the distributable plugin.
3. Write owned synthetic fixtures, strict readers and independent validators.
4. Implement export with byte-identical unchanged output and preservation of
   unknown/untouched records. Relocate only references whose meaning is proven.
5. Select variants through validated configuration and version pins.
6. Test malformed input, limits, no-op, one small edit, corruption rejection and
   host import → edit → export → application/patch paths.
7. Run a legal local game-runtime check separately. A byte round trip does not
   prove that branching, fonts or rendering work in the actual game.

Use `scriptneko.sdk.testing.exercise` and the
synthetic engine/profile starters (`examples/game_plugins/README.md` in the source archive).
Codecs receive bounded bytes/streams, not arbitrary host paths. They do not
launch processes, write the installed game or upload its resources.

## Do codecs need to build installers?

No. Rebuild the correct native output and preserve the host's source/version
evidence. The shared host creates binary deltas, branding, two-file patch ZIPs,
backups and restore behavior. Do not put a second installer in each engine.
Profile-driven installation of extra loaders/fonts is not currently a general
automatic contract; explicitly supplied patch extras use the shared workflow.

## Support evidence, not a blanket engine claim

The current collection includes independent families such as KiriKiri, BGI,
RealLive, Ren'Py, Unity containers, HyPack and Siglus containers, with very different
resource coverage. “Container supported” does not mean all dialogue/texture
variants are editable. Protected or unknown layers remain blocked.

Use the installed manifest, codec/profile README and validation for the exact
game edition. Review dialogue, container and image support separately.

For BC1/DXT1 use [`decode_bc1_rgba` and `encode_bc1_indices`](sdk-reference.md#decode_bc1_rgba).
For BC3/DXT5 use [`decode_bc3_rgba` and `encode_bc3_palette_indices`](sdk-reference.md#decode_bc3_rgba).
Provide a complete level and explicit dimensions. Each writer only changes
selectors when the original block palettes can represent the requested RGBA
pixels exactly. Other colors produce a `representability` error. Archive, DDS, mip, row-order and texture
metadata still belong to a separately validated codec variant.

The MAGES providers illustrate this separation: one provider handles explicit
MPK/PNG/DDS formats, while `vn_mages_sc3` requires an explicitly supplied ordered
character map for its text format. A profile must pin all required providers,
source hashes and configurations. Missing characters remain a typed refusal;
text extraction does not imply new glyph or font support.

The Ponscripter provider also keeps strict existing variants separate from
explicit stored-byte archive names, advisory BMP metadata, wide indexed PNG
views and the documented fixed Ciconia text serialization. These are bounded
variants, not extension-based fallbacks. A profile should identify the source
language actually selected by its parser rather than infer it from a VNDB title.

A graphics profile may deliberately select only raw PNG members from an
archive, while compressed scripts and other members remain opaque. Preserving
those unselected bytes during rebuild does not make them editable. Native
regions, linked frames and transparent padding also have different editing
constraints; keep the profile's exact image variant and dimensions.

Compiled Ren'Py profiles also select an explicitly qualified compiler/runtime
variant. Direct Say, Menu and translation literals can be editable while shared
opaque aliases stay read-only. A parsed RPYC container with no qualified text
roles does not establish dialogue support. Archived `.rpy` files are not selected
when the installed loader ignores them; a readable source suffix alone does not
prove that editing it changes the game.

No DRM bypass, unlawfully acquired keys, original game assets or borrowed code
without license compliance belongs in a public plugin. Legal uncertainty stops
the affected feature while independent safe work can continue. See
[licensing](../reference/licenses.md).
