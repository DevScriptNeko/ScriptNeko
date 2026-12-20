# Historical Steam format analysis — 15 October 2026

This record summarizes the **pre-implementation** investigation of five supplied Steam installations. No production code or game files changed during this analysis. Later historical implementation results are separate in the [SDK implementation record](NATIVE_ENGINE_IMPLEMENTATION_PLAN.md) and [engine queue](NATIVE_ENGINE_QUEUE.md). The former plugins have since been archived/replaced; consult the [current rewrite status](../development/game-plugin-rewrite/STATUS.md) before assuming support.

The full original investigation is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path. Private inventories and analysis scripts are under `.artifacts/steam-analysis-2026-10-15/` and are excluded from public source packages.

## Investigated editions

The input directory was `C:/Program Files (x86)/Steam/steamapps/common`. The five new installations were **amehazu, narcissu2, NEKO-NIN exHeart Demo, Sunflower Pie and RicaMode_trial**. Summer Pockets REFLECTION BLUE was still downloading and was skipped. Previously handled Aokana, Katawa Shoujo and Noratoto were not re-counted. Steam tools were not treated as games.

### TyranoScript V5 — amehazu

Local runtime/configuration identified TyranoScript V5 (`500`), configuration 5.00 and game 1.04. There were **125 valid UTF-8 KS files** across the main and translated branches, plus **268 game graphics** (197 PNG and 71 JPEG). The 4,917 × 7,375 title image required full-resolution tiling rather than downscaling.

The adapter needed an inert parser preserving macros, labels, jumps, command parameters, comments and line endings, including locally tolerated unterminated quotes. Character markers, selected text attributes and HTML text were distinct from embedded JavaScript/CSS and paths. The active English branch used `sf.trans=3` and `scenario_en/`; other language branches could not simply be translated together. The preliminary 1,784 English candidate lines were not a final editor-unit count. Electron/Chromium `.pak` files were not game-dialogue archives.

The local V5 parser and [Tyrano author's repository](https://github.com/ShikemokuMK/tyranoscript) were format evidence. Contemporary V6 documentation did not define this V5 dialect, and an ISC label in the wrapper did not establish the engine code's license.

### NScripter / Ponscripter — Narcissu

The supplied Steam/SDL2 port identified Ponscripter, but its exact commit was unconfirmed. Two NSA archives contained **3,334 entries**, including 155 NBZ/BZip2 payloads. All NBZ streams passed bounded decode/recompression; the full NSA writer was not yet implemented. `0.utf` had 93,821 CRLF lines and 467 labels. The set included **664 images** and two custom SUB files with 73 timed subtitles; SUB was not SubRip.

The parser needed context for active Japanese/English branches, comments, commands, variables and custom procedures. The 17,045 caret-prefixed lines were not an accepted dialogue count. Bitmap masks, sprite cells, native path bytes and active text selection required preservation. Four face fonts lacked 14 of the 18 Polish letters, so UTF-8 file output alone could not prove Polish rendering.

The [Ponscripter fork](https://github.com/sekaiproject/ponscripter-fork/tree/4f887b86be6dc3e232a20a0527d6264924641bdb) was GPL source evidence. Engine-code licensing did not authorize redistribution of the game's assets.

### YU-RIS — NEKO-NIN exHeart Demo

The EXE version was `0.555.0.0`, archive variant **YPF 500**, and YBN structure version **555**; these were different identifiers. Eleven actual archives contained **11,980 entries**. `op.ypf` was MPEG-PS video, not a twelfth archive. Seven source TXT scenarios used CP932, while `bn.ypf` held 357 YBN modules. The 9,832 PNG entries included shared payloads, not necessarily that many unique images.

This YPF variant required 64-bit offsets, its specific encoded-name-length table and MurmurHash2. An older CRC32 reader gave wrong results. Exact payload aliases were valid: `st.ypf` had 6,830 names but only 2,738 unique ranges. Editing an alias required copy-on-write while preserving other references, gaps and tails.

Static tracing supported E-Ris TXT loading, but did not fully prove live override precedence or target-language rendering. YBN was not an interchangeable string table. [GARbro](https://github.com/morkt/GARbro/blob/master/ArcFormats/YuRis/ArcYPF.cs), [MurmurHash2](https://github.com/aappleby/smhasher/blob/master/src/MurmurHash2.cpp) and [VNTranslationTools](https://github.com/arcusmaximus/VNTranslationTools) were comparison sources. YPF_Tool lacked a declared license and its code was not to be copied.

### Visual Novel Maker — Sunflower Pie

Local GS runtime data declared document version `1.0.1112`, not a proven engine-build version. All **181 prepared `.json.js` files** were read without executing JavaScript. Reversing the local transform produced a single checked `GS.dataCache[...] = <JSON>` assignment. The corpus contained six scenes, six character records and nine language profiles; those profiles did not prove complete translations.

The preliminary counts of 468 `gs.ShowMessage` commands, 106 `gs.ShowText` commands and 708 localization IDs were different measures. All **216 resource PNGs** also required the preparation transform despite their ordinary extensions. The writer needed to restore that transform, retain UID/LCID/control flow and target the active language package with its default-package/defaultText fallback. Runtime `gs.Script` content remained inert data; no `eval`, Node VM or game-runtime import was permitted.

### SakanaGL — RicaMode_trial

The `SSXXDEFL` SX index had structural version 1.0; the DLL release version remained unconfirmed. After transformation and Zstandard decode, it described **1,303 resources, 1,319 names and three stores** (`0`, `snd`, `img`), about 568 MB in total. Resources included 262 raster images, ten KAG-like KS files, 136 SK files, 106 SCP files and 294 UI files.

SK/UI used FAFA prelexed tokens and string tables; SCP contained UIScript/StageScript. Translating every dictionary string would damage identifiers and code. Only three representative raster files received full SDK decode/no-op checks at this stage; all image headers were checked, but a full pixel-corpus pass was not claimed.

SX, all three SXSTORAGE files and two JSON manifests formed **one atomic package**, with coupled offsets, alignments, sizes and MD5 values. The edition needed its own variant because newer tools offered additional key mechanisms. [Official packaging tools](https://github.com/djkotori/rpgcobo-tool/tree/bdf74fa5e4502e6ff2fb0b323ddf1950c1da9801) and the [GARbro SX reader](https://github.com/kyororay/GARbro/blob/aefc0b490538e7c00970546417f0496c8a8fc3fe/ArcFormats/SakanaGL/ArcSX.cs) informed the analysis; the latter explicitly had `CanWrite=false` and was not a ready writer.

## Required SDK work and acceptance order

The then-current 256-source limit could not represent Tyrano or VN Maker honestly. The plan required a public loose-file codec, coherent bounded file/byte/metadata budgets across upload/resume/import/export/project ZIP, and relative-path-preserving folder intake. Saves, caches and unrelated user files were not to be included automatically.

SakanaGL additionally required a public multi-file package contract with source roles, edition fingerprints, immutable upload plans, cancellation, idempotency and atomic publication. Codecs could not gain private access to neighboring server paths. BMP support, exact raster representability, native encoding and independent font/runtime checks were shared requirements.

The recommended order was **SDK foundations → Tyrano → NScripter/Ponscripter → VN Maker → YU-RIS → package SDK/SakanaGL**. A writer could be marked ready only after native no-op, changed-output re-read and preservation checks. This was a dependency-driven work order, not a popularity ranking.

All analysis was static: bounded headers, indexes, text structures, compression and selected images. No EXE, DLL or game script was executed. No full application regression was claimed because production code/configuration was unchanged. Format recognition, runtime behavior, source licensing and the permissibility of accessing a protected edition remained distinct decisions.
