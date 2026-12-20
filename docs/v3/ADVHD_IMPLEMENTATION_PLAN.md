# AdvHD / WillPlus — If My Heart Had Wings

Historical implementation and acceptance record for the supplied edition.
The former `advhd` package was later archived/replaced. Plugin names, SDK
milestones, corpus counts and live-process observations below describe that
recorded snapshot, not current availability. Current support follows the
[rewrite status](../development/game-plugin-rewrite/STATUS.md) and the
[new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). No game or
provider validation was repeated for this documentation review.

## Scope

Implement an engine plugin through the existing SDK 2.10 / Game Asset API 1.
The game recipe selects the confirmed archive, scenario and image variants;
the host keeps authorization, uploads, jobs, project publication and exports.
Installed game files are read-only test inputs. Rebuilt files go into a separate
managed test destination. No game executables, launchers or patch scripts run.

## Work and acceptance order

1. Inventory the supplied installation: archive indexes, member types, script
   grammar and source fingerprints. Treat this as a specific supplied edition;
   existing backups or restoration scripts do not prove another edition matches.
2. Implement a streaming ARC v2 reader and writer, including the explicit script
   byte rotation, UTF-16 names, relative offsets and unchanged member preservation.
   Validate malformed indexes, paths, overlaps, limits and cancellation boundaries.
3. Implement a bidirectional WS2 adapter for the grammar confirmed by the corpus.
   Expose dialogue, speakers and choices with stable record identities, retain
   commands, and relocate validated addresses when string lengths change. Reject
   unsupported opcodes, variants, encodings and invalid output explicitly.
4. Implement native PNG and PNAP image adapters: independent editable frames,
   dimensions, alpha, offsets and descriptor preservation. Decode .mos only through
   its explicitly selected PNG rule. Preserve original bytes for no-op edits.
   Premultiplied PNA pixels must have an exact inverse; unsupported colors fail
   instead of silently altering the requested image.
5. Register one AdvHD plugin and a declarative, fingerprinted game profile. Keep
   game names, source selections and codec parameters out of host/application code.
   Document how the community adds tested variants and recipes, with source notices.
6. Test small generated fixtures, then every real WS2 and image container. Check
   no-op identity, representative text and image edits, pointer/metadata invariants,
   native ARC rebuilding, source immutability and bounded memory/disk use.
7. Exercise the actual host/plugin pipeline on a disposable project: normal editor
   import and save, graphics localization, native export, and ZIP transfer retaining
   recipe/configuration/source lineage. Check the live expert-import catalog after
   the managed application restart. Run targeted existing native pipeline checks;
   do not repeat unrelated application suites after individual parser edits.

## Boundaries of verification

Byte-level and pixel-level reconstruction does not certify glyph rendering in
the game. A target code page requires matching engine/font support. Record these
limits separately; do not claim a game boot or visual verification that was not run.
Do not bundle copyrighted game files with source, fixtures or distributable plugins.

## Initial evidence — 2026-10-15

The installed executable is AdvHD. All supplied ARC indexes use the Will/Pulltop
v2 layout. Rio.arc contains 160 WS2 scenarios and one data member. Images include
native PNG (also named .mos) and PNAP containers in Chip, Graphic and SysGraphic
archives. Detailed inventories and disposable real-data checks live under
`.artifacts/advhd-tests/`, outside the distributable plugin.

## Source decision

The modified `Rio.arc` contains five malformed WS2 scripts. Independent parsing
confirmed invalid opcodes or addresses inside text; neither guessed replacement
opcodes nor nearest-address relocation are accepted. The user pointed to
`Rio.arc.bkp` as the alternate source. That backup passed 157/157 scenarios and
43,913 dialogue/choice units with its separate `imhhw-original` grammar and CP932.
The published profile therefore pins its hash under the native name `Rio.arc`.
The ready import directory contains a separate renamed copy plus the selected
graphics; the installed files are untouched.

The profile includes Chip1–6, Chip+, PCHIP and optional SysGraphic. Additional
Graphic.arc assets were audited too; two large PNAP collections exceed the
existing image-document pixel budget, so that archive is explicitly outside
this profile. Global resource limits were not raised to hide this limitation.

## Acceptance evidence — 2026-10-15

- 146 targeted tests passed across the AdvHD codecs, installed-plugin host,
  native workspace/configuration, export, SDK, ZIP-native lineage and recovery
  suites. The architecture check reports 535 modules and no violations.
- The isolated full application imported all ten pinned sources: 157 WS2 scripts,
  43,913 units and 3,602 graphic frames. The editor exposes 95 nonempty text files;
  the other 62 scripts remain part of native reconstruction.
- An unedited native export retained the SHA-256 of every archive. Normal editor
  changes to a longer line and an explicitly empty target, plus approved PNG/PNA
  localizations, exported through the installed codecs. The exported text, empty
  target, original infinity symbol and edited frame pixels were verified again.
- A project ZIP of 6,042,757,011 bytes passed normal export, chunked upload,
  validation and import into a second project. Native export from that restored
  project matched all ten edited archive names, sizes and SHA-256 values, plus
  the translation/image selection evidence. Installed source hashes stayed intact.
- PNG preview optimization passed the image/host tests and a separate real-data
  HTTP import/thumbnail/preview/no-op export proof using RGB/ICC and indexed PNGs.
  Ten real PNG samples decoded 3.87 times faster with identical RGBA pixels. The
  long full-corpus run had already loaded the previous preview encoder; the
  optimized path was checked separately rather than repeating that import.
- The live V3 process was replaced through its managed restart endpoint. Health
  is ready, and the catalog exposes this profile with read/write availability and
  the expected backup fingerprint. Plugin/source packages include the upstream
  license notices and exclude private game assets and development artifacts.

Machine-readable local evidence is under `.artifacts/advhd-tests/`. File-level
acceptance does not establish game runtime/font compatibility; the CP932 and
oversized-PNA limits above remain explicit.

## Host performance finding from the large ZIP exercise

The roughly 6 GB project package exposed repeated full `preview()` validation
in transfer validation, `_import()`, `apply()` and `stage()`. Some validation runs
while the import owns a database write transaction. This can delay other writers
for minutes on a large project. A separate host improvement should reuse an
immutable, attested validation result and keep expensive work outside the write
transaction while retaining tamper/TOCTOU checks on every consumed payload.
No verification was disabled or bypassed to accelerate this acceptance test.
