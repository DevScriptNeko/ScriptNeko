# Gry3: follow-up results, 23 October 2026

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Work followed the [plan](GRY3_FOLLOWUP_PLAN.md) after the [22 October stage](GRY3_EXTENDED_STATUS.md). Two transport extensions are implemented/tested. This does not complete every game's dialogue/image support. Old projects, pinned codecs and historical ZIPs are neither migrated nor replaced.

## Implemented packages

| Package | Version | Actual scope |
| --- | --- | --- |
| `vn_siglus_container` | 1.0.0 | Clear header92 Scene catalog, raw members, empty/equal exact no-op only |
| `vn_aquaplus_container` | 1.2.0 | Existing SDAT/TEX plus separate ordinal transport for colliding names |

Both require SDK **2.20** and are disabled by default. The isolated host loader confirmed manifest-matching registrations. No profile implying editable dialogue was added. The existing **17 data packages / 30 profiles** remain valid and are not automatically repinned to new variants.

## Siglus: qualified transport without scene-content decoding

`vn_siglus_container:scene-opaque` **1.0.0** requires `siglus-scene-header92-opaque-v1`. It validates clear indexes, strict UTF-16LE names, matching counts, table order, bounds, safe names and nonoverlapping stored scenes. Private index fields are bound to the canonical source. Keys retain ordinals; names end in `.scene-raw` to avoid implying decompressed text.

| Local source | Members | Metadata | Additional-layer flag |
| --- | ---: | ---: | ---: |
| Rewrite+ SceneEN | 168 | 33,508 bytes | 0 |
| planetarian HD ES SceneES | 33 | 1,980 bytes | 1 |

All **201 stored spans** passed raw reading and independent hash comparison of addressed bytes. Both complete archives passed empty no-op and equal no-op for three selected members. Original full SHA/stat values remained identical. Output went only to a bounded counter/hash sink; no resources were saved and no flag changed.

Writing permits only identical-byte preservation. A changed replacement is rejected before output, without guessed relocation or appending a changed scene. `can_write` describes this limited rebuild, not dialogue editing. There is no XOR, masking, key recovery, scene decompression, EXE/Gameexe reader or game execution. Content-layer function remains a separate [Siglus gate](SIGLUS_SCENE_FACTS.md).

Independent review found three prototype defects, fixed before native proofs: unbounded recursion in a forged index and source/output cursor movement through callbacks. Snapshots now have a fixed bounded shape; each read/write owns an absolute position. Controlled `tell/seek` and incomplete-object diagnostics were also closed. **30 tests** and 1,000 independent mutations of generated data produced zero uncontrolled errors in that series. This is not a security guarantee for arbitrary Python plugins.

The exact contract and primary sources are in [SCENE_OPAQUE_FORMAT_FACTS](../../../plugins/engines/vn_siglus_container/SCENE_OPAQUE_FORMAT_FACTS.md). Private final-code proof: `siglus/native-proof.json` in this stage's evidence directory.

## AQUAPLUS: repeated native names

New `vn_aquaplus_container:sdat-ordinal` **1.0.0**, configuration `steam-filename-pack-ordinal-v1`, distinguishes physical records by ordinal. The SDK sees `records/000000/<portable-native-name>`. Native names are validated before prefixing; traversal and device names remain forbidden. Data is not deduplicated, and engine lookup semantics are not guessed. Native names, order and unchanged bytes are preserved.

- Metadata for **18 archives / 55,996 records** was admitted. For the 17 previously accepted sources, exact metadata, ordinals, offsets and sizes matched the existing parser. This qualifies indexes, not every member body.
- Previously rejected Exi build 6086398 contains **304 records**: 303 TEX and one EXI, with one colliding-name group. Empty/equal export of the complete **26,780,480-byte** archive is byte-exact; three non-font equal spans were checked.
- A generated **41-byte** replacement was appended only in RAM. At most eight offset/length bytes changed for one record; every other byte, name and ordering remained identical. Reread recovered the generated payload.
- Exi's full SHA/stat values and code pins remained unchanged. The other 17 indexes have metadata/stat equivalence; they are not credited with complete-payload no-op under this new variant, which was performed only for Exi.

Whole-container hashing/copying includes opaque bytes, including uninterpreted font bytes. Fonts were not selected individually or decoded. No resources were written to disk and no game executed. A generated payload change proves transport, not editing of unknown TEX or EXI.

The new variant has **37 tests**. An original-data host pipeline combines two colliding TEX images and an opaque Scene: it imports two distinct images, retains exact no-op, changes one image, rereads output and preserves the second image, opaque member and entire Scene. Registrations/pins match manifests. Existing `sdat` **1.0.0** and `tex` **1.0.0** remain unchanged. See [plan, sources and full results](SDAT_ORDINAL_PLAN.md). Private receipt: `ordinal-sdat/native-proof.json`.

## Concrete unresolved structures

**AQUAPLUS BIN:** a census of all 929 non-font BIN records in admitted outer SDAT found no STSC/CSTS magic. DBD heuristics were not accepted as a record/dialogue schema. New `ScriptEnvelopeProbe` reads at most four signature bytes and is not an editing format. Nine tests and the final 929-prefix run passed; full SHA/stat values of both DataBase2 files stayed unchanged. Column types, record boundaries and reference proof, or actual STSC scripts with a grammar, remain missing. See [facts](AQUAPLUS_DIALOGUE_FACTS.md).

**Compact TEX:** six additional repositories and 20 source files did not establish the descriptor-to-pixel-format mapping. A matching payload size does not uniquely select BCn, channel or palette. No speculative decoder was added; ordinal access to Exi does not resolve its inner format. See [sources/results](COMPACT_TEX_FOLLOWUP.md).

**Last G00:** an independent token counter without a pixel buffer confirmed a complete declared LZ stream. The additional **12,400,010 bytes** are unnecessary to finish that stream, but sources do not explain their function. The complete file remains opaque, without trimming or weakening the old codec. SHA/stat values stayed unchanged. See [facts](G00_TAIL_FOLLOWUP.md).

## Verification and local distribution

Final regression: **666 tests passed**, including 77 new cases in this stage. Ruff passed; **651 modules / zero architecture violations**, **41 valid manifests**, catalog **17 data packages / 30 profiles** without errors. Isolated `PluginManager` loading of both packages passed. The prior 488 host checks and client tests were not repeated: their code, SDK, limits, apply flow and patcher were unchanged.

New ZIPs are in `.artifacts/game-plugin-rewrite-gry3-followup-20261023/plugin-packages-reviewed/`. `game-plugin-packages.json` binds package/member SHA values. Static host inspection and current-source comparison passed.

| Local ZIP | Files | Size |
| --- | ---: | ---: |
| `vn_aquaplus_container-1.2.0.zip` | 11 | 76,027 bytes |
| `vn_siglus_container-1.0.0.zip` | 6 | 24,863 bytes |

Total: **17 files / 100,890 bytes**. Source allowlist: **2,561 files and 35 LICENSE paths**, including the new Siglus package license. Native receipts pin current code exactly; the unchanged patcher's receipt still matches its sources. Current summary: `final-verification.json`.

Contents comprise original code, manifests, documentation and licenses only. No plugins, patches or game resources were published or automatically activated in the running application. Private evidence: `.artifacts/game-plugin-rewrite-gry3-followup-20261023/`.

No modified-game runtime test was performed. KIF/NPK2, additional keys and unresolved transformations remain excluded under the user's rules. Publication still requires rights/license and exact-edition review; this stage guarantees neither legality nor complete localization.
