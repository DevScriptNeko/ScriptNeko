# Gry3: extended graphics, dialogue and larger profiles

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

This is the historical result of the **22 October 2026** stage. The [23 October follow-up](GRY3_FOLLOWUP_STATUS.md) records later work; versions/packages below remain preserved snapshots.

Work followed the [first Gry3 report](GRY3_STATUS.md) and [extension plan](GRY3_EXTENDED_PLAN.md). Confirmed results and open gates are separate; this does not certify complete localization of all eight games.

## Ren'Py: compiled literals and combined recipes

`vn_renpy_container` **1.3.0** registers separate RPYC format **1.0.0** for explicit dialects **6.16.5.525** and **6.99.12.4.2187**, with default `unlocked` metadata. Its original bounded grammar treats instructions as inert data. It uses no `pickle.loads`, constructors, game imports, compilation, decompilation, lock changes or EXE secrets. Code/tests contain no game resources.

| Source selection | Readable literals | Editable | Read-only |
| --- | ---: | ---: | ---: |
| DDLC: 22 nonempty RPYC of 35 in `scripts.rpa` | 10,855 | 10,854 | 1 |
| Katawa: 22 nonempty loose default-English files | 31,042 | 31,040 | 2 |
| All separate languages/variants of both games: 299 RPYC | 354,333 | 352,029 | 2,304 |

The last row includes parallel language versions, not 354,000 unique story dialogues. Nonempty fields do not establish all engine-generated text. Expressions, code, control flow, character definitions, fonts and unqualified syntax remain outside editing.

Complete read and empty/equal export of **299/299** belong to the separately preserved implementation SHA before a behavior-neutral classification-cache optimization. Final code passed 299/299 exact comparisons of projection fields, types, spans, diagnostics and private state: zero differences. Three actual final-code writes through `FormatRegistry` cover both dialects, literal growth and an empty target, preserving other instructions, slot 1 and source digest. Earlier full-export evidence is not reassigned to a newer SHA. See [RPYC sources and details](RPYC_SOURCE_FACTS.md).

Separate data packages combine qualified dialogue and standard graphics:

- `profile_ddlc_localization`: one recipe, `scripts.rpa` and `images.rpa`, 455 PNG/JPEG images and the literals above. Other records pass through.
- `profile_katawa_shoujo_localization`: 11 separate source selections. Default English uses 22 loose dialogue files and two archives with 1,646 images. Other languages are not mixed with English. The shared Polish archive merges disjoint text/image rules only with identical SHA and codec.

Independent audit confirmed **12/12 bindings**. Six new-recipe tests include three complete original-data workspaces: import, no-op, RPYC growth, PNG edit, reread and opaque-byte preservation. No complete actual-host import of all 299 real RPYC files or modified-game execution was performed.

## G00: additional explicit variants

`vn_reallive:g00-extended` **1.0.0** separately supports type 1 palettes, type 2 regions, the proven empty Flush byte, linked regions and zero region entries. It preserves layers, indexes, palettes, coordinates, headers and non-pixel metadata. Palette edits require existing colors; linked views must request consistent pixels. Tall atlases use bounded views without raising the SDK's individual-PNG limit.

Original `vn_reallive:g00` becomes **1.0.1**: reading/LZ grammar remain identical; writing adds a strict canonical snapshot and private input capture before callbacks. This closes confirmed callback substitution of `document.raw`. CLANNAD profile **1.0.1** pins it; projects are not migrated and earlier proofs/ZIPs remain separate. Seven current actual exports and two sparse tests passed. A projection of 18 functions found only the original `encode` changed.

The final set contains **4,221 physical G00 files**:

| Recipe | Images with read/exact no-op | SDK views | Opaque passthrough |
| --- | ---: | ---: | ---: |
| planetarian HD ES, build 9521431 | 61/61 | 300 | 0 |
| Rewrite+, build 9931954 | 4,159/4,160 | 9,893 | 1 |

Every accepted image also fits the calculated native literal-write bound. This does not guarantee every target is representable: palette, linked-region and pixel-coverage constraints remain. One file has an unqualified **12,400,010-byte** extra tail. Separately proven opaque transport preserves the whole file without trimming or guessing its image interpretation.

`profile_planetarian_hd_es_graphics` and `profile_rewrite_plus_graphics` contain 61 and 4,160 sources respectively, with pinned SHA, versions and configurations. The first requires SDK **2.20**, the second **2.21**. The shared plugin name `vn_reallive` does not change identification of these games as Siglus. Profiles contain no dialogue/scenario interpretation.

Evidence distinguishes revisions: 3,565 accepted old-codec observations retain unchanged read/LZ functions and separate current write checks. A fresh final-code run covered all 656 extension candidates: **655 decode/no-op passes and one explicit opaque record**. Eleven representative actual original-edit probes and all original SHA/stat guards were refreshed. This was not an edit of every image, complete actual-host import or modified-game execution. See [G00 sources/limits](G00_EXTENDED_SOURCE_FACTS.md).

## AQUAPLUS: qualified TEX

`vn_aquaplus_container` **1.1.0** retains clear SDAT and adds a separate Texture RGBA/LZSS codec. The basic variant preserves unknown tails on no-op without relocating them on edits. A separate fixed-tokens variant qualifies the exact Parts/Anime layout: it retains flags, references, lengths, offsets and tail; changes only literals; and rejects targets inconsistent with LZSS references.

The full proof covers **197 PatternFade/loose TEX records**: **195** passed read and empty/equal export; **193** also passed original fixed-token edits and reread. Two other descriptors were rejected on read; two RGBA images with unqualified tails allow read/no-op only. All seven sources retained full SHA/stat values. A small actual-host flow retained the entire archive on no-op, changed one TEX, checked all 90 records and reconstructed the result from a **9,805-byte** delta.

The denominator 197 does not cover every image in these installations. Another **305 non-font Exi TEX** records have a different header; bounded metadata/source review did not establish their pixel format. Ten font-named records were excluded before body reads. Metadata for 481 nested Model PCK files passed clear SDAT but contained MDL/ANM, without direct TEX. These formats, other descriptors, BIN scripts and fonts are not declared supported.

`profile_aquaplus_steam_graphics` contains only two confirmed PatternFade recipes: **90 and 102 images**. It excludes five loose samples, Exi and models. Seven original binding tests check import, no-op, edits, opaque bytes, foreign fingerprints and representation refusals. See [sources/gates](SIGLUS_AQUAPLUS_SOURCE_FACTS.md).

## SDK and applying many files

SDK **2.21** raises the shared physical-source limit to **8,192**. A profile above 4,096 requires explicit `min_sdk: "2.21.0"`; 16 MiB metadata and 16 GiB data limits remain. Import/export of 4,160 original generated files preserved every byte. Schema, both loaders, upload, export and apply tests cover 8,192/8,193 boundaries; independent review confirmed consistency.

Installer **1.4** retains the two-file ZIP and extends total destinations to 8,192, with a separate 4,096-extra limit. It also reads 1.3 packages with extras. An actual final-EXE test with **8,192 generated files** passed: `--verify` **2.543 s**, `--apply` **56.516 s**, `--restore` **68.340 s**. Every output, the two ZIP files and one changed destination (38-byte payload) were checked. This is not a benchmark of 8,192 simultaneously changed files.

An earlier restore exceeded 300 seconds. Removing repeated name-set construction/full external-directory traversal fixed the measured overhead. A new local read scope retains per-file checks, locks, identity, hashes and final validation without caching contents. Tests and independent review passed. Final EXE SHA-256: `8546a93139f84f7fb887b0dae22dd1d9c9e7390d68519346963891878135162f`; version **1.4.0**; source fingerprint `04747526830553effe67fe46628949b47f0a45e372acc1633f4ec5e25049b49e`.

## Final checks and packages

- **589 rewritten-codec/profile tests passed** on final code.
- **488 host checks passed**, plus 32 SDK tests and six large-source tests, including an actual generated 4,160-file workspace.
- Nine local-read-scope and 18 ZIP-inspection tests passed. Repeated reviews/earlier runs are not added to these groups.
- **195 JavaScript client tests**, TypeScript boundaries and Ruff passed.
- Architecture: **647 modules, zero violations**. **40 manifests**, complete catalog of **17 data packages / 30 profiles**, zero errors.
- Source allowlist: **2,540 files, 34 LICENSE paths**, excluding private evidence and historical plugins.

Nine local ZIPs were built from final sources:

| Package | Version | Files | ZIP size |
| --- | --- | ---: | ---: |
| `vn_reallive` | 1.1.0 | 8 | 68,851 bytes |
| `vn_renpy_container` | 1.3.0 | 11 | 111,726 bytes |
| `vn_aquaplus_container` | 1.1.0 | 7 | 39,294 bytes |
| `profile_clannad_graphics` | 1.0.1 | 5 | 2,355,858 bytes |
| `profile_ddlc_localization` | 1.0.0 | 5 | 15,800 bytes |
| `profile_katawa_shoujo_localization` | 1.0.0 | 5 | 178,566 bytes |
| `profile_aquaplus_steam_graphics` | 1.0.0 | 5 | 10,734 bytes |
| `profile_planetarian_hd_es_graphics` | 1.0.0 | 5 | 52,160 bytes |
| `profile_rewrite_plus_graphics` | 1.0.0 | 5 | 3,052,284 bytes |

Total: **56 files, 5,885,273 bytes**. Each ZIP passed static host inspection and repeated byte comparison against current sources; its receipt records ZIP and member SHA values. Final packages: `.artifacts/game-plugin-rewrite-gry3-extended-20261022/plugin-packages-reviewed/`. Earlier `plugin-packages-final` remains a snapshot before final documentation fixes; use `plugin-packages-reviewed`. Previous-stage packages were not replaced.

Verification did not alter installed games or confirm activation in the open UI, complete actual-host import of every image, or modified-game behavior. New packages remain deliberately disabled by default. Private evidence: `.artifacts/game-plugin-rewrite-gry3-extended-20261022/`. No packages/patches were published; ZIPs contain no games, fonts or keys. Protected KIF/NPK2 and additional Siglus keys were not bypassed. Complete Siglus/BIN contracts remain open. There is no legal guarantee or claim of complete dialogue, image and runtime coverage. [Summer Pockets full export](SUMMER_POCKETS_CURRENT_STATUS.md) remains separately open.
