# Independent plugin rewrite: status

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. New projects only. The former 28 packages, their tests and implementation-dependent tools remain in local, unpublished `reference/game-plugins/legacy-2026-10-22/`; a checksum register verifies relocation. New packages are optional and disabled by default.

**`D:\Gry2` has a separate [current scope/result matrix](GRY2_STATUS.md).** Registry, test and package counts below concern completion of the first `D:\Gry` collection. Later additions have separate reports.

The running application registry was refreshed through a supported restart after verifying no active jobs. Checks confirmed 24 plugins, absence of the former 28 packages, five indexed profiles and disabled state for all 16 new extensions. The local ZIP set has **16 packages / 87 files / 3,217,248 bytes**; every package passed static host inspection without executing code. Nothing was published and no tunnel or AI model was started.

**No edition below has confirmed complete behavior in a running game.** Container, text-parser, image-codec and runtime compatibility are distinct scopes. Container reading/rebuilding does not imply dialogue or translated-image import. No game EXEs were executed, installations replaced or protection layers reversed.

## Local edition queue

| # | Edition | Implemented and verified scope | Remaining scope / decision |
| --- | --- | --- | --- |
| 1 | The House in Fata Morgana | Independent standard XP3 and clear KAG using generated data. | Local XP3 marks resources protected. **The user confirmed skipping them**; no profile bypasses flags. |
| 2 | Higurashi Ch.1 Onikakushi | Separate data profiles: 42 EN source files (18,156 literals) and 538 loose PNG. Full local host import/no-op/edit/export/delta checked. | MG compilation, Unity containers, actual in-game source selection, fonts and runtime remain unconfirmed. The source profile does not promise an installable translation of compiled scenes. |
| 3 | CLANNAD | RealLive SEEN, 235 uninterpreted records, byte-exact no-op. Separate profile for 3,248 G00 images: 1,785 type 0 and 1,463 single-region type 2; all decode/no-op exact. Pixel edits in both variants and host import/export of two samples checked. | One palette type 1 and 324 multi-region images excluded. No scenario-transform, font or runtime qualification. The EXE name does not establish Siglus. |
| 4 | Umineko Question Arcs | Clear Ponscripter WH EN: 39,814 lines / 67,347 fragments. `0.utf` profile, complete host flow and edited-output delta. Separate NSA raw method 0 and clear NBZ method 4: 1,011/1,011 bzip2 streams checked for CRC, length and EOF; 354,623,611 → 940,128,328 bytes consumed only for SHA-256/counters. | Other methods, image interpretation/profile, fonts, branching and runtime unconfirmed. Clear NBZ excludes key tables and implicit extension codecs. |
| 5 | STEINS;GATE | New MPK 2.0 raw reader/rebuilder; local streaming container verification. | SC3, character tables, images and edition profile not implemented. |
| 6 | Danganronpa 2 | AGAR 1.1: four catalogs and small raw no-op. Separate PAK offset-list: 1,542 catalogs accepted, one refusal; 230 PakText no-op only. LIN2 fixed-bytes: 1,921 file no-ops, 22,609 simple fragments; generated equal-byte edit/reparse in RAM for 1,555 files. | LIN has no relocation and edits only fixed-length UTF-16LE literal spans. Bytecode, BOM/NUL/padding and boundary CR/LF remain untouched; internal controls opaque. No dialogue/speaker inference, DR2 profile, images or runtime test. |
| 7 | The Nonary Games | Inventory and format-provenance research; 999 and VLR assessed separately. | Outer BIN has transformed metadata/records with unresolved function. No keys or transforms implemented. |
| 8 | Little Busters! English Edition | New LUCA clear PAK: five of 19 local archives pass strict metadata validation; generated-data writer. | Other flag/layout variants, bytecode, text and CZ unqualified; FONT rejects name collisions. |
| 9 | Wonderful Everyday | ARC20: 36 of 38 catalogs, metadata preservation and small raw no-op. | DSC/CBG/BSE not decoded. DSC table transformation and unknown header field have a [separate gate](BGI_DSC_FORMAT_FACTS.md). Two archives reject name collisions/record limits. No dialogue/image profile. |
| 10 | Muv-Luv Alternative | AGES 7 and local RIO/ICI/RUO identification; source research. | Not interchangeable with another `Rio.arc`. Variant, structures and transformation functions remain unresolved. |
| 11 | Fata Morgana: Requiem | Shared standard XP3 codec checked with generated data. | **Protected layer skipped at the user's request**, as in #1. |
| 12 | CHAOS;CHILD | MPK raw: across both games, streaming verification covered 21/25 containers, 40,343 members and 8,489,437,096 bytes. Separate MPK zlib qualified by sources/tests; 626/626 compressed `chara.mpk` records, 4,977,725 → 33,428,292 bytes, valid Adler-32/EOF/length. | Three shader containers across both games reject nonportable names. SC3, images and profiles remain separate. Zlib verification interprets no member contents and proves no runtime behavior. |
| 13 | Utawarerumono: Mask of Truth | New clear Steam SDAT: 8/9 catalogs pass; small raw no-op exact. | `Exi_UT2.sdat` rejects name collisions. Inner TEX/scripts and edition profile unconfirmed. No binary decrypting helper or EXE patch is used. |
| 14 | Great Ace Attorney Chronicles | ARC7 PC extended-name: 583/587 catalogs; eight `msg*.arc`, 134 members / 763,770 bytes, standard zlib and exact no-op. Separate profile for 121 loose clear GMD `0x10302`: 2,196 units, 636 empty/control records omitted; all no-ops exact. Host import/edit/export/delta checked. | Four ARC files have an unqualified size-field variant `0x41` (possibly another length bit; no protection inference). GMD supports only clear LE label32/bucket64 with markers preserved. Keyed GMD, complete scenarios, TEX, fonts and runtime remain outside qualified scope. |
| 15 | Witch on the Holy Night | HFA: 50/52 catalogs, opaque/raw transport, small byte-exact no-op. Four CTD headers identify LENZU; sources describe this layer as custom Huffman/LZ77 compression, not automatically protection. | [CTD/LENZU gate](HUNEX_CTD_FORMAT_FACTS.md): no decoder/writer proof or confirmed CTD relocation. MZP/CBG/runtime unqualified. Two HFA refusals: name collisions and individual-record limit. |
| 16 | Fate/stay night REMASTERED | FPD inventory and primary-source review. | Index, names and payload have separate transforms and scrambler material. Function/basis unresolved; no implementation. |

## Evidence and reproducibility

- Public `tests/test_rewrite_*.py` use original generated fixtures. Host-contract tests remain engine-independent.
- Final new-component set: **280 tests passed**, Ruff clean. Registry: **24 manifests**, comprising 12 codec packages, four data packages (five profiles) and eight existing utility plugins. Derived-record snapshots are compared to canonical metadata reading, including private fields excluded from public SDK equality.
- Two-package starter and tests: [examples/game_plugins](../../../examples/game_plugins/README.md).
- Private `.artifacts/game-plugin-rewrite-20261022/` reports contain counts, digests and checks, without published dialogue, images or keys.
- `native-host-verification.json` covers Higurashi's 42 sources/538 PNG, Umineko `0.utf`, GAA's 121 GMD and two G00 samples (one per variant). Selected sources have exact no-op; edits affect selected sources, sample deltas reconstruct results, originals remain unchanged and working copies were removed.
- [Local ZIP packaging](DISTRIBUTION.md) checks manifests, licenses, source allowlists and static package import without executing code. It grants neither rights to publish third-party material nor an automatic legal audit.
- CLANNAD, Umineko and Onikakushi profiles have confirmed VNDB IDs `v4`, `v24`, `v67`. GAA Chronicles includes two visual novels, so a single ID is intentionally omitted. Further metadata retrieval still requires user action.
- No automated report confirms running-game acceptance or rights to publish translations. Missing documentation alone does not prove unlawfulness; unresolved layers are documented rather than guessed.

## Basis and limits

See [inventory](INVENTORY.md), [engine sources](ENGINE_SOURCE_GATES.md), [remaining layers/gates](REMAINING_FORMAT_GATES.md), [Polish/EU/publication analysis](LEGAL_AND_SOURCES.md) and [new plugin standard](../NEW_GAME_PLUGIN_STANDARD.md). Subsequent components extend the same matrix. A recognized signature or repacked container alone never earns a game a “full support” label.
