# New game-engine plugins — design standard and implementation plan

Design decisions: 21 October 2026; independent-implementation rules: 22 October 2026.

## Gate effective from 22 October 2026

New codecs are independently implemented. The previous 28 packages were moved to local `reference/game-plugins/legacy-2026-10-22/plugins`, retaining licenses and verified file digests in ARCHIVE.json. That directory is outside plugin discovery, published-source collection, and application distribution. Old projects are neither migrated nor reassigned to new implementations.

1. Do not copy closed game code or other implementations without complying with their licenses. Record format-fact provenance before implementing.
2. Do not bypass DRM, activation, license checks, or effective technological protection. Evaluate XOR, hashing, and compression by actual function, not name.
3. New packages contain no original game dialogue, graphics, fonts, archives, or keys. Published tests are synthetic or have documented distribution licenses.
4. Codecs operate on local bytes/streams supplied by the host and send no assets to external services. Optional VNDB metadata retrieval is separate, explicit, and sends no game files.
5. Use the existing public SDK. Separate engine code from declarative JSON game/edition profiles and versioned parser variants.
6. Do not guess unknown formats. Unknown protection/transformation layers stop that scope while safe independent work continues.
7. Unchanged export is byte-identical. Editing preserves structure, commands, metadata, untouched records, and integrity. Small changes and malformed/foreign input rejection have separate tests.
8. Distinguish synthetic tests, local reads of authorized copies, and actual game tests. Successful round-trip alone does not prove game-runtime behavior.
9. Before public release, document sources, licenses, Polish/EU legal constraints, and unresolved risks. Do not guarantee legality without evidence.

### Start with accessible resources

Attempt a profile whenever the required resources can be handled without breaking encryption, bypassing controls or relying on an unresolved legal basis. Check the exact installation and each independent source. An unfamiliar extension or a compressed container alone is no reason to skip a game. Continue with verified plain resources if a different part is blocked. A user-supplied key does not establish permission.

For XP3, inventory the index before testing content. An unmarked record in a mixed archive warrants review only if its access is demonstrably independent and permitted. Keep protected records, unknown filters, signatures and integrity checks intact. The current SDK refuses mixed archives. Do not remove flags, replace checksums, reinterpret a warning file as content or feed an inventory-only snapshot to an extractor. Test exact no-op output and edited native re-import before publishing a recipe. Report dialogue, graphics and source-backed speaker links separately.

From the repository root with the development environment active, run `python -m tools.xp3_profile_check path/to/data.xp3`. The default reads only metadata. Add `--verify-clear` after reviewing permission and format to stream standard checksum checks for eligible text and art. The output contains aggregate counts. Passing a checksum does not certify a format or authorize distribution.

Initial collection of 16 local editions: [Inventory](game-plugin-rewrite/INVENTORY.md). Later collections have separate plans/results: [12 Gry2 builds](game-plugin-rewrite/GRY2_STATUS.md), [eight Gry3 builds](game-plugin-rewrite/GRY3_STATUS.md). RPYC, G00, TEX, and larger profiles have an [extended report](game-plugin-rewrite/GRY3_EXTENDED_STATUS.md). [Follow-up](game-plugin-rewrite/GRY3_FOLLOWUP_STATUS.md) covers Siglus transport and ordinal SDAT. [Gry5](game-plugin-rewrite/GRY5_STATUS.md) is a separate research stage: 16 editions, actual existing-codec trials, and explicit gaps without claiming new profiles/full-game support. New collections do not resolve earlier limitations. Legal basis/limits: [Legal and sources](game-plugin-rewrite/LEGAL_AND_SOURCES.md). Private local-file fingerprints/reports stay in publication-excluded `.artifacts/game-plugin-rewrite-20261022/`; they do not authorize asset publication.

This document records the agreed VN-engine rewrite direction for **new plugins and new projects**. It does not plan old-project migration, preservation of their historical codecs, or compatibility with old import paths. Recording host extensions here does not mean they are implemented; the table distinguishes status.

## 1. Shared decisions

1. One engine plugin may implement multiple codecs and games.
2. Shared engine code is separate from game/edition recipes.
3. Game profiles are separate JSON data packages, installable from repositories without adding code to engine-plugin folders.
4. A game's parser variant is a versioned implementation in the plugin, selected by profile configuration. JSON contains no scripts/module imports; new algorithms cannot be delivered by recipes alone.
5. Plugins read/rebuild original game formats. ScriptNeko owns patch generation, installers, backups, progress, and recovery.
6. VN-engine plugins/profiles are intended as optional user-installed additions; the base distribution need not include every game/engine.
7. Plugin, codec, profile, and parser-variant IDs/versions are explicit and independent. Dropping old-project compatibility does not permit version guessing or automatic latest selection.

## 2. Implemented and pending

| Component | Status |
|---|---|
| Public plugin API 2 and SDK 2.21.0 | Available; optional canonical VNDB ID; up to 8 192 physical sources |
| Dialogue formats, archive/image codecs, multifile package codecs | Available |
| Game profiles registered through plugin setup() | Available |
| Pinned versions, validate_config, export checking, byte-identical no-op | Available |
| scriptneko.sdk.testing.exercise and integration tests | Available |
| Descriptive game_profile_catalog index | Available; not a substitute for recipes |
| Profile platform/distribution | platform/distribution fields in index, visible in profiles/wizard |
| HTTPS catalog and individual plugin ZIP installation | Available; installed plugins start disabled |
| Shared Windows patcher: deltas, ZIP, EXE, backups, restore | Available for replacing existing files |
| Standalone JSON profile packages and host loader | Available since SDK 2.20.0: game_profiles_file, strict validation, no package-code execution |
| Engine-plugin and separate-profile starter | Available in examples/game_plugins; invented format, synthetic public-SDK acceptance suite |
| Local-edition support/evidence matrix | [Status](game-plugin-rewrite/STATUS.md) separates containers, text, graphics, runtime tests |
| Profile dependency on engine | Host checks pinned IDs/versions/configurations before I/O; automatic dependency download is unimplemented |
| Custom patch-wizard files/folders | Host embeds them in EXE, preserves backups, supports restore |
| Automatic extra archive/font/loader selection by profile declaration | Separate contract extension; currently unsupported |

Authors must not pretend missing features exist. JSON does not automatically install/enable engines. Starter examples do not replace real game-variant, large-data integrity, or game-runtime testing.

## 3. Responsibilities

| Layer | Responsibility |
|---|---|
| Engine codecs | Structure recognition, reading, validation, native reconstruction |
| Parser variant | Explicit game-specific commands, records, encoding, or image differences |
| Game/edition profile | Sources, edition identification, asset rules, codec versions/configuration |
| ScriptNeko host | Projects, languages, permissions, originals, edits, progress, cancellation, export validation |
| Shared patcher | Binary deltas, release materials, player-file checking, installation, backups, recovery |

Plugins use only public `scriptneko.sdk` and documented modules, including `scriptneko.sdk.testing`. They import no private repositories, Flask, host runtime, or another plugin's private code. The host supplies bytes/bounded streams; codecs receive no installed-game path and never write there themselves. The host derives apply plans from frozen imports and verified relative paths.

## 4. Reference plugin structure

This is a proposed starter layout, not a new loader requirement:

```text
my_engine/
  plugin.json
  plugin.py
  README.md
  LICENSE
  requirements.txt          # only when external dependencies are needed
  codecs/
    archive.py
    scenario.py
    image.py
    package.py              # only for related sets of files
  variants/
    game_variant.py
  tests/
    fixtures/               # small synthetic or redistribution-authorized samples
    test_archive.py
    test_scenario.py
    test_image.py
    test_roundtrip.py
```

Not every engine needs every module. Manifests declare only implemented capabilities. The current host provides SDK 2.21.0; declare min_sdk from actual features used. Profile data packages require at least 2.20.0; more than 4 096 physical sources require at least 2.21.0. Future host features receive explicit contracts before plugin use.

New edition profiles live in separate data packages with `game_profiles_file: "profiles.json"` and only capability game_profiles. The host loads the same canonical GameProfile model as existing APIs. Packages have no entry point, services, actions, or executable dependencies. Pinned codec references may target separate engine plugins. Do not create another recipe format or frontend-hardcoded game lists.

## 5. Codec and export contracts

- Archives: inspect, read_member, rebuild.
- Dialogues: parse, render, stable unit identifiers.
- Graphics: decode, encode, stable frame/layer identifiers.
- Related files: PackageCodec API 2, explicit project-language context.
- Configuration: validated before expensive work, without variant guessing.

Quality rules:

1. Unchanged export returns identical original bytes.
2. Text edits preserve commands, character context, unknown fields/records. Writers repair required lengths, indexes, offsets, and checksums.
3. Image edits preserve untouched frames, geometry, positions, and alpha.
4. Unsupported variants/unrepresentable characters produce specific errors; silently dropping characters or changing encoding is forbidden.
5. Untranslated assets retain originals. Deliberately empty translations differ from missing translations under the host contract.
6. Large archives use streaming, limits, and cooperative cancellation. Small sample games do not justify loading multigigabyte archives into RAM.
7. Identical exports should be deterministic where the native format permits. Preserve untouched compressed/encrypted fragments where valid for the format.
8. Parser state alone does not prove span/offset/writer-flag validity. Compare those against canonical source-metadata reads before writing; hashing original bytes does not detect substituted derived fields. ArchiveMember.state is excluded from public SDK equality, so private records require separate strict checking.

A small patch is not an unconditional codec guarantee. Measure patch size after small edits and document formats forcing large archive changes. Delta algorithms belong to the host, not engine plugins.

## 6. Game profile and support declaration

Profiles identify a game/edition, sources, dialogue/graphic rules, codec versions, and variant configuration. Verified editions use SHA-256 fingerprints of relevant sources. Do not remove fingerprints merely to admit unknown editions. Clearly distinguish generic engine profiles from confirmed edition profiles.

Optional canonical vndb_id uses `v123`, without URLs, leading zeroes, or null. Add it after confirming the correct VNDB title; omit the whole field when ambiguous. It replaces neither edition fingerprints nor platform/distribution. IDs may prefill VNDB Companion, but fetching metadata remains explicit. Profiles/descriptive catalogs must agree on the ID.

A common metadata model is still to be designed to distinguish:

- dialogue import/export;
- graphic import/export;
- supported variants and language/character/font limits;
- automated-test scope and exact edition identification;
- modified-file checks in the running game;
- experimental/verified status for a stated scope.

Currently README and [Results matrix](game-plugin-rewrite/STATUS.md) carry this information. Do not invent fields in the current strict profile schema. can_write=True denotes a real tested writer, not proof that a game accepts output or displays every required glyph.

## 7. Patcher and future installation strategies

Plugin authors implement no private patch generator, installer, file-replacement script, or backup handling.

```text
originals → plugin import → ScriptNeko edits
          → verified native export
          → shared binary deltas + ZIP/EXE/README
          → player-file checks → installation → optional restore
```

Native plugin export requires a matching set of existing source/output files. Release authors may independently add custom files/folders in the patch wizard, such as fonts, EXEs, or prepared patch.xp3. The host validates paths/hashes, embeds bytes in the EXE, backs up replaced files, and removes newly added files during restore. It never executes bundled EXEs. This is not an automatic profile-declared export strategy; that needs a separate shared-contract extension/game test. Recipes must not bypass the boundary through shell commands.

## 8. Plugin preparation and acceptance

1. Identify sources, exact edition, structure, and runtime limits.
2. Prepare small fixtures and byte-identical unchanged-export tests.
3. Implement codecs/separate parser variants through public SDK.
4. Add edition profiles, manifest declarations, and descriptive catalogs when registering profiles through the existing method.
5. Run codec, malformed-data, limit, and cancellation tests.
6. On copied game data, check import, several text edits, image edit, export, patch, installation, repeat installation, and restore.
7. Run the copied game and check scenes, branches, characters, fonts, text lengths, and images. Separate reconstruction results from actual runtime results.
8. Publish code, manifests, profiles, licenses, and support-scope reports without original game files.

Public harness scriptneko.sdk.testing.exercise supports formats, archives, packages, and images. Small native fixtures are capped at 64 MiB; large games need separate streaming/resource measurements.

Acceptance includes at least:

- byte-identical no-op and repeated identical-change exports;
- shorter/longer/empty text, characters, commands, identifiers;
- preservation of untouched resources and parser-unknown data;
- pixels, alpha, dimensions, edited-image frames;
- malformed/truncated input, wrong variants/versions/encodings;
- memory/size/work-time bounds and cancellation;
- patch size after editing a few dialogues;
- installation against matching files, refusal of foreign changes, restoration of originals.

Existing helper tools:

```powershell
.venv/Scripts/python.exe tools/check_plugins.py --load
.venv/Scripts/python.exe tools/game_profile_catalogs.py --write --plugin my_engine
.venv/Scripts/python.exe tools/game_profile_catalogs.py --check --plugin my_engine
```

These validate contracts and perform trusted plugin registration; they do not automatically prove game behavior. Data-package loaders register profiles without code import. Descriptive catalog generation still does not create recipes. A working two-package/test example is in [examples/game_plugins](../../examples/game_plugins/README.md).

## 9. Implementation order

- [x] Complete standalone-profile ownership/pinned-codec contracts.
- [x] Implement JSON profile loading and pre-import validation.
- [x] Document support/evidence in matrix/READMEs; UI metadata remains future work.
- [x] Provide a working starter with public harness/synthetic tests.
- [x] Rewrite initial components and test host native import/edit/export/patch locally.
- [ ] Verify the first complete edition's runtime, including fonts/branching.
- [ ] Finish remaining scopes under source/protection gates.
- [ ] Add new-installation-file strategies when required by a selected engine.

Unchecked items remain plans, not completed work. This list adds no old-project migration or parallel legacy SDK.

## 10. Related documents

- [Public SDK](PLUGIN_SDK.md): implemented plugin APIs.
- [Native-asset codecs/profiles](GAME_ASSET_PLUGINS.md): technical contracts.
- [Parser variants using CatSystem2](CATSYSTEM2_PATCHES.md).
- [Existing HTTPS catalog and ZIP installation](PLUGIN_DISTRIBUTION.md).
- [Extended repository/profile-package plan](EXTENSION_REPOSITORIES_PLAN.md).
- [Patch generator](GAME_PATCH_RELEASE_API.md) and [installer](GAME_PATCH_RUNTIME.md).

This document governs rewrite scope: **new projects, one new standard, no old-project compatibility work**.
