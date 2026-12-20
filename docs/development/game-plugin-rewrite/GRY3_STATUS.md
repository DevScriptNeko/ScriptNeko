# Third collection: qualified scopes and results

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. All **eight builds** in `D:\Gry3` were inventoried: **7,491 files, 19,615,979,539 bytes**. The [plan](GRY3_PLAN.md) records order and acceptance criteria; [source gates](GRY3_SOURCE_GATES.md) record format sources and protection boundaries.

Archive indexing, image decoding, dialogue editing, container rebuilding and running-game behavior are separate results. No games were executed or installed files replaced. Reports and local scripts remain outside distribution in `.artifacts/game-plugin-rewrite-gry3-20261022/`. Profiles do not infer store or VNDB identity from folder numbers.

## Edition matrix

| Folder/build | Identification and confirmed scope | Limit / next layer |
| --- | --- | --- |
| `345611/894149` — The Fruit of Grisaia | `cs2` Ares 2.6.1.67 metadata and installation name `fruitofgrisaia_install.vdf`. All 22 non-font KIF files have first-record marker `__key__.dat`. | Only clear headers were inspected. The format source requires a scheme/passphrase and encryption for this variant. No EXE secrets were sought, indexes/resources decoded or misleading support profile added. |
| `623081/9521431` — planetarian HD, ES files | Siglus 1.1.134.0, `planetarianHD_ES.wmv`, `SceneES.pck`. Of 61 G00 files, seven are type 0 and 54 type 2. All **13** fitting the current variant (seven type 0, six single-region type 2) passed decode, exact empty/equal no-op and an original pixel edit/reread in RAM. | The other 48 are multi-region type 2, rejected by the single-region variant. PCK, Gameexe, DBS and dialogue lack a qualified parser. This is a local ES file set, not proof of a complete base edition. No new graphics profile. |
| `698781/2691100` — Doki Doki Literature Club! | Ren'Py **6.99.12.4.2187**. All four RPA indexes pass the explicit Python 2 variant. `images.rpa` has **455 images: 442 PNG and 13 JPEG**; complete decode and exact empty/equal no-op passed, as did whole-archive no-op and an original PNG edit followed by rereading every member. Separate graphics-only profile. | `scripts.rpa` contains 35 RPYC, four CHR and three TXT according to index metadata only. Their contents were not read and no dialogue parser was added. Loose RPY belongs to the engine, not the game scenario. JPEG remains subject to strict SDK pixel representability. |
| `702051/25184393` — The Song of Saya | JAST `Song of Saya for Steam` 1.0.0.0 metadata; five non-font archives have NPK2 headers. | Headers only. The primary format source requires an external AES key for the index and payload. No keys were acquired, reader/profile added or protection judgment made from the cipher's name alone. |
| `1149551/6086398` — AQUAPLUS, title not established locally | 27 files, no EXE. **8/9** SDAT archives pass complete metadata validation of the existing clear `Filename`/`Pack` variant: **29,172 members**. | `Exi_UT2.sdat` refuses duplicate/colliding names. Path rules were not weakened to conceal ambiguity. BIN/TEX/PCK, scripts and images were not decoded; no profile. |
| `1151451/6150670` — AQUAPLUS, title not established locally | 25 files, no EXE. **9/9** SDAT archives pass complete metadata validation: **26,520 members**. | Container structure only, not dialogue/image support. BIN/TEX/PCK remain uninterpreted. Folder names do not establish edition or store; no profile. |
| `1680001/9931954` — Rewrite+ | Siglus **1.1.137.0**. All **4,160 G00 headers** checked: 885 type 0, 3,062 type 2 (2,675 single-region), 213 type 1. Four selected small type 0/type 2 images passed full read, no-op and original edit/reparse in RAM. | No complete decode of 4,160 images at this stage. Type 1/multi-region were unsupported by the current codec. `SceneEN.pck`, Gameexe, OVK and dialogue need separate qualification; no new profile. |
| `3068301/22296932` — Katawa Shoujo | Ren'Py **6.16.5.525**. **9/9 RPA**, 1,955 members under strict index reading. Graphics archives `data.rpa` (1,641) and `lang-pl.rpa` (five) contain **1,646 images: 1,156 PNG and 490 JPEG**. All passed decode and exact empty/equal no-op on the final codec. Separate graphics profile; the actual host was checked with all five images in the smaller source. | Other archives include compiled RPYC, audio, movies and fonts, outside this graphics profile. No clear game scenario sources or qualified dialogue parser. No full-host import of all 1,646 images. |

## Ren'Py: separate historical formats

`vn_renpy_container` **1.2.0** adds separate codec `vn_renpy_container:rpa3-py2` **1.0.0**, configured as `{"variant":"rpa-3.0-python2-single-segment-v1"}`. The source index must use protocol 2; changed indexes remain protocol 2. Protocol 4 is not substituted merely because the modern ScriptNeko host can read it.

DDLC indexes start memo numbering at 1. The new variant admits a bounded dictionary of unique entries while prohibiting memo overwrites, container retrieval through aliases, cycles, constructors, imports and executable opcodes. The base codec retains its dense numbering and protocol 4 writer. Its **1.0.1** fix hardens derived-snapshot/member-map validation: copying captures fresh private records before output callbacks, and binds source state to operation start.

New `vn_renpy_container:raster` **1.0.0** uses public SDK `RasterImageCodec` for explicit PNG/JPEG. It adds no RPY compilation, RPYC decompilation or execution from RPA indexes. Published fixtures are original; game resources do not enter ZIP packages.

## Two graphics profiles and final proofs

- `profile_ddlc_graphics:rpa3-py2-build-2691100` **1.0.0**: one source, 455 images. Disjoint `*.png`, `*.jpg` and `*.JPG` rules cover exactly 442 + 9 + 4 members, with no ambiguity, omitted images or extras. Final hardened-code tests completed RAM decode/no-op, a PNG change and reread of every member, with unchanged original full hash/metadata. A small actual-host fixture imported one image and retained the other 454 as passthrough. Export and a **72,949-byte** delta reconstructed the exact result; this was not full import of 455 images.
- `profile_katawa_shoujo_graphics:rpa-build-22296932` **1.0.0**: two sources, 1,646 images. Fresh case-sensitive rules cover exactly all 1,641 + five images. Complete final RAM decode, exact empty/equal no-op and repeated full SHA of both sources passed. The actual host imported all five `lang-pl.rpa` images, retained exact no-op, changed one PNG pixel, checked all 29 output members and reconstructed the result from a **131,450-byte** delta.

Both host fixtures removed their private workspaces/exports after path verification. Reports bind results to current codec-source SHA values. Following independent snapshot-validation review, both qualifications were repeated on final code. Each data profile contains five files and no entrypoint/executable component. Both pin `rpa3-py2` and `raster` **1.0.0**. A profile does not automatically install or enable its separate engine.

## Final checks and local packages

**580 tests passed**: 501 rewrite-component tests and 79 additional host checks. Ruff, **35 manifests** and the catalog of **12 data packages / 14 profiles** passed. Independent review repeated 40 codec/profile tests plus 21 original VM/raster probes; repeated runs are not added to 580.

The source allowlist covered **2,493 files and 29 LICENSE paths**, explicitly including both new profile licenses and excluding `.artifacts` and historical `reference`. Local game reports are not public fixtures.

| Package | Files | ZIP size |
| --- | ---: | ---: |
| `vn_renpy_container-1.2.0.zip` | 8 | 65,298 bytes |
| `profile_ddlc_graphics-1.0.0.zip` | 5 | 9,320 bytes |
| `profile_katawa_shoujo_graphics-1.0.0.zip` | 5 | 9,445 bytes |

Total: **18 files, 84,063 bytes**. Each ZIP passed static host inspection, repeated SHA calculation and byte comparison against current sources. Location: `.artifacts/game-plugin-rewrite-gry3-20261022/plugin-packages-final-20261022/`. Older packages remain historical snapshots. Nothing was published; activation in the running UI was not confirmed.

## Scope boundaries

Grisaia/Saya operations involving protection or unresolved access remain skipped under the user's rules. Their source gates explain transformation function without a legal guarantee. Independent clear-metadata readers and standard-image tests can proceed separately.

No edition here has confirmed modified-game runtime behavior. A first probe does not replace complete actual-host qualification. Profiles remain disabled by default; no plugins/patches were published and old projects were not switched to new codecs.

Later RPYC, G00, TEX and larger-profile work is in the [Gry3 extension report](GRY3_EXTENDED_STATUS.md). The counts and ZIPs above remain the historical first-stage result. Adding this collection did not complete the previously open [Summer Pockets full-export scope](SUMMER_POCKETS_CURRENT_STATUS.md).
