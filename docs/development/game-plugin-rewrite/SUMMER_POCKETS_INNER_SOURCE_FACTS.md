# Summer Pockets 1.4.2.1: SCRIPT and CZ sources

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

The 22 October 2026 review concerns the replacement installation supplied by the user: build 22108909, PE 1.4.2.1. It records facts needed for independent dialogue/image reading and editing, not qualification of the whole game, scenario execution or publication of its contents. The document author did not read installation payloads; local observations come from separate agent reports. No upstream tools, EXE, helpers, game code or Python plugins were executed.

These are primary repositories of **tool authors**, not an engine publisher specification. No implementation or dependency is adopted. Prior code exposure is recorded; no formal clean-room claim is made. See [legal and distribution boundaries](LEGAL_AND_SOURCES.md). Exact source URLs are retained below.

## Pinned sources and licenses

| Source | Reviewed files and provenance | Intended use |
| --- | --- | --- |
| G2 lbee-utils `69a238702a83690a4da53fb8611206b496fdd150`, CZ crate | `cz/Cargo.toml` declares GPL-3.0-or-later, with separate GPLv3 `cz/LICENSE`; workspace author G2. `common.rs`, `dynamic.rs`, `color.rs`, `compression.rs`, `formats/cz0.rs`, `cz1.rs`, `cz3.rs`, `cz4.rs` have no separate overriding notices. README credits LuckSystem and historical GARbro without a complete pinned provenance chain. | Behavior/field facts only; no copied or translated functions and no library import. |
| G2 luca_script, same pin | Its Cargo file has neither `license` nor `license.workspace`; workspace supplies only author. No crate LICENSE, root LICENSE or license header in `main.rs`/`utils.rs`. README generally declares GPLv3; that discrepancy is not a complete per-crate license determination. | Experimental framing facts, compared with another source; no implementation or complete opcode table adopted. |
| morkt GARbro `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0` | `ImageCZ.cs`: per-file MIT, morkt 2019. Reads CZ0/1/3 and part of CZ2; writer explicitly unimplemented; no registered CZ4 signature. | Independent confirmation of chunk units, pixels and predictor. MIT is neither writer proof nor rights to game images. |
| GARbro `GameRes/Image.cs`, same pin | Per-file MIT, morkt 2014. `ReadColorMap`/`ReadPalette` distinguish RgbA from BgrA. | Channel-order facts; no helper adopted. |
| wetor LuckSystem `8146592658f61cd4016464fa67da6348c6bbc3af` | Root MIT, copyright WéΤοr 2026. Reviewed `script/*`, `game/operator/{SP,util,opcode}.go`, `czimage/{cz,lzw,util,cz4}.go` have no separate license. Older `e1f3a212368af7080029a8e531bca3466849b9da` has a zero-byte LICENSE. | Public format facts. Current MIT is not automatically applied retroactively to every earlier contribution. |
| SummerPocketsRB support commit `26e2a73ea11f06c93b71f94dc9ca435c33c89c18` | `data/SummerPocketsRB.py`, `.txt`, `data/base/summerpocketsrb.py`; author “danil”, 28 June 2025, described Steam support. Their history at the reviewed pin records that contribution. Root MIT was added later in `8c7a89b14e93cb5a66b698b936b864592685699a`, 2 May 2026; no separate file notices. | Facts about a dialect different from older SP/Switch. No plugin files copied or `core` executed. |
| thedanill LB_repack `b4da9adb769f2298ba7463040322593c2e1fd4e0` | `README_en.md`, `steam/core/{assembler,disassembler}.py`, `utils/helpers.py`; no LICENSE in the inspected tree or separate notices. Describes LBEE and credits LuckSystem and masagrator/NXGameScripts. | Comparison facts only. No code, examples or bundled SCRIPT.PAK adopted; special scenario data not read. |
| masagrator NXGameScripts `f0c6f0d847ea3bf7ca6f6b5b43101cdb003d52ea` | Summer Pockets REFLECTION BLUE folder has `script_{assemble,disassemble}.py`, `image_{unpacker,repacker}.py` and converters; no tree LICENSE or separate notices in those four files. Image unpacker delegates CZ to LucaSystemTools. | Older Switch-variant facts only; no execution, copying, dependencies or opcode-map transfer to Steam. |
| G2, The CZ# Image Formats v0.2, 28 June 2024 | Two-page PDF on the author's website; no explicit license in the inspected content. | Format facts and reference, without copied text, pictures or diagrams. Discrepancies below prevent using it as the sole parser contract. |

An empty historical LICENSE or missing crate declaration does not prohibit studying format facts, but does not authorize adapting code. Tool licensing is separate from rights to the game and translation.

## CZ transform function

A separate targeted local sample identified 239 CZ prefixes: CZ0 × 25, CZ1 × 110, CZ3 × 24 and CZ4 × 80. This was not a complete image census. Depth values were 8/32 and 248; the last needed separate investigation. See [table analysis](SUMMER_POCKETS_TABLE_ANALYSIS.md) for its exact bounds.

A later complete header census, private `all-cz-headers.json` in `game-plugin-rewrite-summer-inner-20261022`, found 10,847 CZ: CZ0 = 345, CZ1 = 944, CZ3 = 2,104, CZ4 = 7,454. Depth 248 occurs in 190 files (158 CZ0 and 32 CZ1); the others use 8/32. Header analysis alone is not complete decoding, writer proof or rendered-color certification.

G2 `common.rs` describes a 15-byte base: four magic bytes, LE32 header length, LE16 width, height and depth, and one unknown byte. Extensions model positions, crop and bounds with conditional extra pairs. Preserve unedited header bytes rather than recreate unknown values. `dynamic.rs` seeks to the declared header end, then reads a palette where applicable and variant data. There is no key retrieval or activation in that path.

| Layer | Publicly described behavior | Independent implementation boundary |
| --- | --- | --- |
| CZ0 | Raw pixels or palette indices, without compression. | Exact geometry/depth-derived size; reject unknown forms. |
| CZ1 | Dictionary-compressed chunks, without a pixel predictor. | Independent bounded reader; do not use generic “LZW” without qualifying this dialect. |
| CZ3 | Same compression, then byte-wise modulo-256 addition of the previous reconstructed row; reset every `ceil(height/3)` rows. | Validate geometry, exact length, resets and every channel; implement the inverse predictor independently. |
| CZ4 | Decompression gives RGB of length `3*w*h` and alpha of length `w*h`; row prediction applies to both before RGBA interleaving. | Initially explicit 32 bpp and exact plane lengths, without extending to unknown depths. |
| Palette | Four-byte RGBA entries; 256 for 8 bpp, selected by indices. | No-op preserves bytes. An explicit writer may represent up to 256 exact colors by updating palette and indices together. No quantization or silent fallback to index 0; outer PAK dependencies remain separate. |

`compression.rs` specifies CZ1/3/4 framing: LE32 chunk count followed by LE32 pairs of compressed **word count** and raw **byte count**. Each payload contains LE16 tokens: literals 0..255 and dictionary references. Dictionaries are per chunk. Public implementations subtly differ in initialization of auxiliary entry 256. A narrow independent reader may reject 256, forward references and cycles; a writer may emit literals only with exact counts. This is an explicit independent design rather than a translation of an author's function. Bound token count, phrase expansion, image output, memory and cancellation.

LuckSystem `util.go` describes a `RawSize` correction related to a carried byte across an LZW split; its reader mainly treats the value as capacity. Do not adopt that as permission to ignore the field. Initially require exact chunk/image lengths; a demonstrated mismatch needs a named variant and evidence. Original chunk boundaries may matter to runtime and synthetic writer tests cannot settle that alone.

The inspected CZ paths describe **compression and pixel representation**, not XOR, secrets or licensing checks. This is positive evidence for independently implementing this layer, not proof that the entire game lacks protection. G2 uncertainly clamps values above 32 to 8; that heuristic is not adopted for 248. Never alter depth or magic to evade rejection.

The PDF confirms lossless compression and RGBA palettes but does not explain 248 or premultiplication. Its diagram says `header_length:u8` rather than the readers' LE32; it calls compressed size bytes whereas inspected CZ1/3/4 code uses 16-bit word counts. Compare sources and synthetic fixtures rather than assuming the diagram is complete.

There is another concrete disagreement: G2 plus `ImageCZ.cs`/`GameRes/Image.cs` describe RGBA palettes, while current LuckSystem `cz1.go` reads them as BGRA. That file calls 248 an 8-bit marker based on lbee-utils, not independent proof. Empty/equal no-op does not verify channel order. The initial independent RGBA variant has two agreeing sources but does not thereby cover every runtime variant. Public review of independent `cz.py` passed 20 tests and 249 additional synthetic phrase streams from a separate generator, without game reads or code changes.

### Explicit tag-248 variants

`cz0-indexed8-tag248-v1` and `cz1-indexed8-tag248-v1` require exactly 248, 64/28-byte headers and a palette with constant RGB. They do not apply a general clamp. Final `cz-tag248-proof.json` confirms all 190 inputs: 158 CZ0 and 32 CZ1, strict W×H index planes, independent full alpha lookup, SDK PNG and empty/equal byte-exact no-op. Synthetic in-memory alpha changes reproduce full RGBA exactly while preserving the header and all 1,024 palette bytes. Source digests/stats stayed unchanged. The writer accepts only existing palette colors and rejects RGB changes. Four additional synthetic tests with nonlinear palettes and aliases confirm rejection of absent alpha values.

The group has 129 white-alpha and 61 black-alpha palettes. Of 190, 172 have identity alpha ramps; the other 18 must not equate index with alpha. Constant white RGB at alpha below 255 excludes premultiplied palette RGB for this white group, not every runtime compositing rule. Equal R=G=B also removes the RGBA/BGRA distinction for this group. This narrow variant rests on the public indexed model and complete witnesses, not changing an unknown tag to 8. The tag alone does not establish access protection.

## SCRIPT dialect versus LBEE prototype

G2 `main.rs` is a prototype for one LBEE script. It shows LEu16 length, byte opcode and byte flag. Its reader adds padding at even length, while tracked positions and writing round lengths to even: a concrete contradiction. A fixed language count and unrelocated jumps when writing raw parameters rule it out as a complete writer contract. Its path has no compression or XOR decoding.

Independently, LuckSystem `script.go` describes a record with LEu16 length including the four-byte header, opcode, FixedFlag, `Len−4` parameter bytes and one alignment byte when Len is odd. `ReadData` unpacks little-endian structure directly. These facts permit independent structural parsing without executing bytecode; they do not authorize running the author's VM or treating every parameter string as dialogue.

The newer `SummerPocketsRB.py` uses UTF16LE text and UTF8 expressions/filenames. MESSAGE contains a voice ID and length-prefixed JP string, followed when JP is nonempty by EN UTF8 and CN UTF16. SELECT has three UTF16 texts; LOG_BEGIN has a separate layout and an explicitly described reduced-field case. VARSTR_SET and DIALOG have further distinct shapes. These are candidates for subsequent verification, not proof that every local occurrence uses the same layout.

`operator/util.go` distinguishes UTF16 lengths in code units from unsigned-negated UTF8 byte lengths, with corresponding terminators. That arithmetic is **length encoding**, not cryptography, secret recovery or XOR. Require strict decoding, field bounds and terminators; malformed strings remain opaque rather than receiving replacement characters.

`base/summerpocketsrb.py` reads length-prefixed expressions/filenames for IFN, IFY, FARCALL and JUMP; older `base/sp.py` instead uses NUL strings. `entry.go` describes local/global labels and inter-file jumps. Resizing records therefore needs a complete, separate relocation model. Merely adjusting a string length and copying other bytes is not proof. An exactly equal-byte writer has a narrower contract; growing output requires evidence for every reference.

The reviewed SCRIPT paths contain direct records, encodings and scenario control. No compression, XOR, key or licensing call was found there. This concerns the specified source files, not automatic qualification of all 427 local SCRIPT.PAK members. If local framing disagrees, do not apply a guessed transform.

### Local structural proof

Separate `script-structural-census.json` found exact EOF at `Len+align2` in 421/427 files. The other six are not automatically assigned that interpretation. The SDK agent confirmed strict lengths, encodings and terminators for recognized fields: MESSAGE = 96,776 (including 155 empty JP), SELECT = 185, LOG_BEGIN = 226, VARSTR_SET = 221 (including six empty), DIALOG = 5. Final `public-script-proof.json` covers 421 accepted members and 288,340 records; partial attempts on other members are excluded.

EN has 97,252 readable units: 501 read-only because of markers, and 96,751 passing independent fixed-width in-memory edits. Every one of the 421 empty/equal no-ops is exact, and source full SHA/stats are unchanged. Six rejected members are unqualified data, not evidence of “six missing dialogues.” This does not settle every control/jump or provide a full-text-support profile.

No complete primary grammar for inline controls or speakers was found. The dedicated plugin passes whole strings. Older `engine/function2.go` merely demonstrates splitting SELECT at `$d`, not a Steam specification. The base plugin's six jump types do not constitute a complete relocator: the opcode catalog includes other control commands such as ONGOTO. Unknown markers/fields remain opaque. Fixed-byte literal writing is a distinct result, not support for every dialogue.

The two-field LOG_BEGIN exception has contradictory source comments about languages, so the independent parser leaves it opaque. Local proof covers 226 ordinary three-field LOG_BEGIN records. Two final regressions for this exception and empty UTF8 forms passed an independent repeat; earlier review of 14 tests and 13 independent target/snapshot probes found no concrete defect either. LB_repack and NXGameScripts also carry strings without parsing `$` grammar. NXGameScripts concerns Switch and different opcode values; it cannot resolve Steam gaps by analogy. Missing rules in these sources do not prove no further public documentation exists.

## PAK dependencies remain separate

LucaSystemTools issue 12, its PakTools structures, G2 `luca_pak/lib.rs`, lbee-restoration NOTES and the author's helper were rechecked. The issue describes zeroed omitted patch entries and necessary extra tables, without a numeric descriptor dictionary. PakTools names only the filename flag; G2 still labels other fields unknown. Restoration confirms PAK overlay assignments and incomplete tooling, but not meanings of descriptors 1/2, 3/1 or bit 0x04. No attached patch/restoration assets were downloaded. LucaSystemTools has root MIT, wetor 2021, with earlier marcussacana credits; restoration has root GPLv3. These are facts sources, without copied code or patch recipes.

The complete census confirms optional12 across all 8,694 records: first four bytes match the LE16 pair at 24/26; second four match 28/30 when the declared header includes them, otherwise zero; third LE32 is zero. This establishes that dependency separately, not the other descriptor types. A missing dictionary permits further research but is not proof of correctness after arbitrary image changes. Export must update known dependencies or prove a narrower invariant-preserving contract. Do not call such limited export support for every image.

## Independent implementation scope

Named CZ0/1/3/4 variants can be implemented for confirmed depths/limits, starting synthetically. Empty/equal no-op must preserve every byte. Editing preserves geometry, headers, palette, all other frames and dependent PAK metadata. Unknown PAK tables need separate qualification even when image encoding succeeds.

An independent structural SCRIPT parser may extract literal fields of opcodes confirmed by a fresh census. Preserve commands, controls, languages outside the profile, parameters, padding and unknown records. Text input must not create controls or bytecode. Scenario execution, EXE decompilation, process keys, fonts and access-control circumvention are outside this work.

Local testing, publishing an original plugin and publishing a translation are separate decisions. This document guarantees neither legality of a particular operation nor distribution rights. One undocumented field does not automatically make further investigation unlawful.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: cz](https://github.com/G2-Games/lbee-utils/tree/69a238702a83690a4da53fb8611206b496fdd150/cz)
- [Source 2: luca_script](https://github.com/G2-Games/lbee-utils/tree/69a238702a83690a4da53fb8611206b496fdd150/luca_script)
- [Source 3: ImageCZ.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Key/ImageCZ.cs)
- [Source 4: Image.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/GameRes/Image.cs#L198-L232)
- [Source 5: 8146592658f61cd4016464fa67da6348c6bbc3af](https://github.com/wetor/LuckSystem/tree/8146592658f61cd4016464fa67da6348c6bbc3af)
- [Source 6: 26e2a73ea11f06c93b71f94dc9ca435c33c89c18](https://github.com/wetor/LuckSystem/commit/26e2a73ea11f06c93b71f94dc9ca435c33c89c18)
- [Source 7: b4da9adb769f2298ba7463040322593c2e1fd4e0](https://github.com/thedanill/LB_repack/tree/b4da9adb769f2298ba7463040322593c2e1fd4e0)
- [Source 8: Summer Pockets REFLECTION BLUE](https://github.com/masagrator/NXGameScripts/tree/f0c6f0d847ea3bf7ca6f6b5b43101cdb003d52ea/Summer%20Pockets%20REFLECTION%20BLUE)
- [Source 9: cz_format_spec.pdf](https://g2games.dev/assets/hosted_files/misc/PDF/cz_format_spec.pdf)
- [Source 10: common.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/common.rs)
- [Source 11: dynamic.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/dynamic.rs)
- [Source 12: cz0.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/formats/cz0.rs)
- [Source 13: cz1.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/formats/cz1.rs)
- [Source 14: cz3.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/formats/cz3.rs)
- [Source 15: cz4.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/formats/cz4.rs)
- [Source 16: color.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/color.rs)
- [Source 17: compression.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/compression.rs)
- [Source 18: util.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/czimage/util.go#L129-L190)
- [Source 19: cz1.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/czimage/cz1.go#L21-L49)
- [Source 20: main.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_script/src/main.rs)
- [Source 21: script.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/script/script.go)
- [Source 22: SummerPocketsRB.py](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/data/SummerPocketsRB.py)
- [Source 23: util.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/game/operator/util.go)
- [Source 24: summerpocketsrb.py](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/data/base/summerpocketsrb.py)
- [Source 25: entry.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/script/entry.go)
- [Source 26: function2.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/game/engine/function2.go)
- [Source 27: 12](https://github.com/wetor/LucaSystemTools/issues/12)
- [Source 28: PakTools.cs](https://github.com/wetor/LucaSystemTools/blob/d84738a787619b77d5b8e49007b16ddbc0c6a74b/LucaSystemTools/LucaSystemTools/PakTools.cs#L216-L244)
- [Source 29: lib.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_pak/src/lib.rs)
- [Source 30: NOTES.md](https://github.com/Danar435/lbee-restoration/blob/d3b9a907b8d2da45035e7c78b7a43cdb4e3014a0/NOTES.md)

