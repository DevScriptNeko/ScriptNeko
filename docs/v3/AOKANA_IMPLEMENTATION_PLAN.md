# Aokana Steam — native asset implementation plan

Historical implementation and acceptance record for the supplied edition.
The former `nekonyan` package was later archived/replaced. The plan and dated
results below do not declare current plugin availability or certify another
edition. Current support follows the
[rewrite status](../development/game-plugin-rewrite/STATUS.md) and the
[new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md).

## Identification and boundaries

The supplied `Aokana` installation is NekoNyan's Unity 2018.2.19f1 port, not the
original BGI/Ethornell edition. `data.unity3d` has a UnityFS header; game-specific
data is stored in custom DAT archives. Implement the observed format under a
dedicated plugin namespace, with a fingerprinted edition profile. Do not claim
BGI support based on the title alone.

Installed game files are read-only evidence. Do not execute or modify its EXE,
managed assemblies or native DLLs. Static metadata/disassembly is research input,
not code to copy into the plugin. Game-derived samples remain in ignored private
artifacts; repository tests use generated fixtures.

## Ordered tasks

1. Inventory source files, native headers, archive paths, fingerprints and
   precedence of base/patch resources. Establish text encoding and actual loading
   behavior through static inspection and extracted data.
2. Implement a bounded streaming DAT archive reader and real writer using the
   public SDK. Preserve source bytes on no-op and retain all unedited payloads,
   names, flags, padding and other native metadata when rebuilding. Verify changed
   member reads against an independent research reader.
3. Implement a versioned scenario adapter for the observed grammar, retaining
   commands, choices, speaker context, stable native identities and text encoding.
   Check changed-length text, Unicode, control sequences and untouched structures.
4. Implement native image decode/encode for the observed formats. Preserve
   dimensions, alpha, layers/frames and metadata. Bound bytes/pixels before
   allocation. Unsupported formats fail explicitly without format substitution.
5. Register codecs and the exact tested edition profile through Plugin API 2 /
   Game Asset API 1. Keep all game knowledge in the plugin, with documentation for
   community-authored variants and provenance of research sources.
   Publish reusable PNG/JPEG/WebP routines as SDK 2.11, using the same bounded
   implementation from KiriKiri rather than copying private plugin helpers.
   Migrate KiriKiri to the public helper and verify its affected tests.
6. Run targeted portable tests while implementing. At the integration boundary,
   verify all relevant real scenario/image files read-only, exact no-op exports,
   representative real edits and malformed/resource-limit cases. Avoid redundant
   multi-gigabyte application/ZIP copies.
7. Exercise normal host import, editor saves, approved graphics and native export
   in a disposable application. Check source immutability, authorization and
   failure publication behavior; run related SDK/host regressions. Restart the
   live server through its managed operation and verify profile availability.

## Acceptance evidence

Reports and local samples belong under `.artifacts/nekonyan-tests/`. Record
corpus counts, exact preservation results, dependency versions and remaining
runtime limitations. File-format tests do not establish game boot, font coverage
or rendering acceptance. Never hide a missing writer or an untested edition
behind a nominally successful profile.

## Acceptance result — 2026-10-15

All seven implementation steps are complete at file-format and application
integration level. The running V3 server was restarted through its managed
operation and exposed `nekonyan:aokana-steam` with read/write availability and nine
fingerprinted sources. The existing KiriKiri profile also remained available
after migrating generic raster work to the public SDK 2.11.

The complete physical corpus passed: 11 DAT indexes / 34,801 entries, 106 text
documents / 95,537 units and 11,804 native PNG/WebP files / 27.5 billion pixels.
The effective profile contains 67 text documents / 50,122 units and 11,784 images;
older masked copies are preserved by explicit rules. All no-op output is exact.
Real changed text, each native raster mode, oversized atlases and a structured
localized `patch.dat` were verified separately.

Final test groups passed: 67 native/raster/host tests; 27 additional affected
KiriKiri image/PIMG tests; 121 generic host/SDK/plugin tests; 27 browser SDK tests;
6 source-checkpoint tests. Architecture boundaries and the dependency lock passed.
Independent reviews found and verified fixes for malformed PNG metadata and
quadratic work calculating UTF-8 field offsets. Source packaging now excludes
nested test/research runtime folders; no game-derived data enters the checkpoint.

Evidence is private under `.artifacts/nekonyan-tests/`:
`dat-format-specification.json`, `archive-native-roundtrip-report.json`,
`profile-bindings.json`, `scenario-verification.json`, `image-corpus-report.json`,
`image-edits-report.json`, `structured-native-localization-report.json`,
`scenario-review-span-fixed-proof.json`, `raster-review-metadata-fixed-proof.json`,
`raster-mutation-smoke-report.json` and `live-profile-proof.json`.

The game was not launched and its assemblies were never executed or modified.
Font coverage and runtime presentation still require a separate in-game check.
The codec does not add a Polish language-menu entry: it replaces the native
English slot and retains the other languages and routing.
