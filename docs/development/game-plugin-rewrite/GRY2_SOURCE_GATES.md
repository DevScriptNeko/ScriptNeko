# Gry2: source gates

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.


Checkpoint: **22 October 2026**. This initial family review separates primary-source facts from actual installation and runtime qualification. It gives no legal guarantee. See the [policy](LEGAL_AND_SOURCES.md). Tool and engine licenses grant neither resource rights nor blanket authority over protection layers. Missing explanations require research, not an automatic prohibition.

No libraries were installed. Games, helpers and downloaded code were neither executed nor copied. The separate local inventory inspected names, PE metadata and bounded headers only; it did not extract resources. Folder IDs resembling appID+1 do not establish titles. The exact original source links and pins remain below.

## Local edition candidates

| Folder/build | Witness | Gate |
| --- | --- | --- |
| 447531/2446240 VA-11 Hall-A | Matching EXE, FORM/GEN8 data.win, 84 recursive TXT files | 72 direct scripts/*/*.txt files, including 24 EN; 12 deeper JP variants. Text grammar is separate from FORM. |
| 648101/4422698 Raging Loop | ragingloop.exe, Unity 2018.3.10, loose PNG/JPEG | Images do not establish the script or container format. |
| 787481/20282248 Ace Attorney Trilogy | PWAAT.exe, Unity 2017.4.8 | Two movie bundles are UnityFS; four .unity3d files have unknown prefixes. MDT/MH/CHO/BIN are not thereby established as GMD. |
| 948741/4031380 AI Somnium Files | Matching EXE/PE, Unity layout | Six extensionless samples are UnityFS. The 2,207 bundle candidates are not 2,207 qualified files. |
| 1044621/8558037 Aokana | Official NekoNyan announcement, EXE, Unity 2018.2.19 | data.unity3d is UnityFS; 11 DAT files with unknown prefixes remain separate. The store page is region-limited. |
| 1989271/20449401 Slay the Princess | Matching EXE, Ren'Py/Python 3.9 | A 7,537,682,380-byte RPA3 archive; 55 loose RPY/55 RPYC files only in engine/common, none in game. |

Existing gates for DR1 (413411), AGAR1.1; SG0 (825631), MPK2; ATRI (1230141), six XP3 archives; and Ever17 (2392501), MPK2 require qualification of actual variants against the existing codecs. Ever17 PE metadata still says CHAOS; CHILD, which is not title proof. Muv-Luv 802881, AGES7 retains a separate unresolved RIO/ICI gate. Initial Summer Pockets 3418571 had 64 zero EXE bytes and 17 nonempty PAK files with zeroed headers. It was skipped under the owner's instruction, without guessing LUCA, Siglus, compression or protection. Later replacement files have separate qualification.

## Unity container versus object formats

Official AssetBundle and compression documentation distinguishes the container, SerializedFile, streamed resources and raw/LZMA/LZ4 compression, but does not specify every historical binary layout. UnityDataTools uses Unity Companion License, not MIT for independent-parser reuse.

Primary tool sources were read, not executed:

- AssetStudio d158e864, Radu/Perfare MIT: BundleFile fields include version, declared file/index sizes, flags, block table and node offsets/sizes/flags/names. SerializedFile has distinct header versions, endianness, objects, types and optional trees. No writer preserving every unknown object was established.
- UnityPy 417d5952, K0lb3 MIT: save_fs reconstructs structures; original mode is not proof of an exact no-op. Decryptors and custom extensions are excluded. Version-dependent bits matter: a later padding bit was used for UnityCN encryption, so no universal mask is valid.
- AssetsTools.NET 2d66992b, nesrak1 MIT: Read/Write is a candidate, not local-game proof. Separate compression dependencies require their own licensing review.

The first independent scope requires an explicit UnityFS version, index and flags, with initial bounded metadata inspection and separate raw/standard-compression variants. Reject unknown bits, protection and custom prefixes. Nodes and SerializedFile remain opaque. No-op copies the original; changed output updates only specified structures while retaining other nodes, names and flags. Never zero unknown or nonzero hash fields. Generated metadata-roundtrip, node-delta, preservation and decompression-limit tests precede profiles. This does not automatically provide a dialogue or texture writer.

UnityPy could be an explicit external dependency rather than independent-codec code. Its MIT license does not clear compression, native texture or audio dependencies. Integration requires pins, per-dependency review, a stream-only interface and no-op/opaque-data preservation. Bundling a runtime, CLI or .NET helper was not approved here.

## GameMaker FORM and loose TXT

UndertaleModTool f43e12c4, a GPLv3 library, is independent research rather than a vendor specification. Do not copy its implementation, decompiler or GameSpecificData. FORM has four-byte chunk IDs and uint32 lengths with variant padding; object pointers require relocation. A clear header does not authorize moving unknown structures. STRG strings may be resources, code or configuration rather than dialogue.

A useful first scope is to qualify the 84 loose TXT files' encoding and lexical grammar, separate prose from IDs, commands and controls, and implement that dialect without CODE/GML decompilation. Independent FORM indexing and copying can proceed; writing opaque chunks initially requires equal lengths. Size changes, STRG relocation, bytecode and fonts remain separate. Prove preservation of every untouched byte.

Sukeban's Fernando Damas explains section E, XS/C decorations, manual # breaks, STOPLIP and meaningful section order independent of displayed numbers in the official 22 October 2018 devlog. These are format facts, not a content or framework license. The parser preserves markers, order and speaker prefixes, editing literals only. Independent scenario_va11.py review checked canonical parse/reparse, tags, prefixes and anchors. The 128 KiB line/translation limit was corrected from code points to UTF-8 bytes. Fifteen generated and real PluginManager profile tests passed without the reviewer reading game prose. Runtime, fonts and bytecode remain unqualified.

## Ren'Py RPY and RPA3

The engine author's loader.py/archiver.rpy at commit f5c62227489ba60939432f0a33dd7eceb6d83b54 carry Tom Rothamel 2004–2026 MIT notices. Official licensing distinguishes dependencies; the whole runtime was not admitted.

The RPA3 clear ASCII header provides the index offset and public XOR value; its zlib index maps names to offset/size lists with optional prefixes. XOR is numeric metadata, not an EXE, network or account secret. Official documentation also states the aim of deterring casual copying. Do not automatically call it nonprotective or decide legal effectiveness merely because it is easy to read. Separate the standard format from custom handlers, extra keys and access checks; actual operation and publication rights remain separate.

Independent scope: bounded RPA3 and generated fixtures, zlib, and an inert data-only pickle VM. Never use pickle.loads, Unpickler, imports, GLOBAL, STACK_GLOBAL, REDUCE, constructors or persistent IDs. Bound bytes, operations, stack, memo/depth, names/segments and integer magnitude; validate types, duplicates, paths, spans and overlaps. Initially support only a single segment with an empty prefix. No-op is verbatim; edits append data plus an independently serialized safe index. Test malicious opcodes, EOF, trailing data, snapshots, cancellation and preservation.

Official say/text documentation supports explicit literal dialogue/menu parsing while preserving commands, indentation, comments, interpolation and tags. Skip Python, screen, ATL and unknown syntax; execute neither RPY nor Character expressions. RPYC, marshal, AST and decompilation are initially excluded. Exact no-op and render/reparse must introduce neither instructions nor control-flow changes.

Slay's loose engine RPY does not establish a game-dialogue profile. An index-only probe, after tests of our own code, admitted 8,211 members using protocol 5, with 124,603 compressed / 626,365 structural index bytes, including 1,002 RPY / 1,003 RPYC files. Neither contents nor upstream serialization were executed. Index presence does not prove semantics, editing or runtime behavior. Official script.py selects compiled archived scripts, not RPY; source-only edits do not qualify an executed Slay translation.

Later rpy 1.0.0 explicitly pins rpy-8.0.3-source-literals-v1 and simple character IDs. [Source facts](RPY_SOURCE_EDITING_FACTS.md) include the exact 8.0.3.22090809 pin and local witness. This version normalizes Unicode whitespace before escapes; later behavior differs. No upstream implementation was ported. After repairing surrogate-escape refusal, 16 generated cases plus independent controls, interpolation, physical-line and forged-span checks passed. The writer canonically reparses and changes only literal interiors, quoting new physical newlines. No game resources were read for that review. There is still no Slay runtime profile, compilation or RPYC deletion.

## First-scope decisions

VA11 lexical TXT is a useful independent editing path. Ren'Py RPY and the RPA index VM have separate gates; compiled-archive precedence prevents source edits from supporting runtime claims. UnityFS needs exact header, flags and writer proof. Unknown PWAAT/Aokana prefixes do not inherit that qualification. None of this authorizes asset publication, bundling all external code, unresolved protection bypass or runtime/font certification.

## Explicit UnityFS variant

The pinned UnityPy enum/read_fs uses old/new flags across the 2020.3.34/2021.3.2/2022.1.1 boundaries; pre-2020 uses the old set. Old 0x200 means encryption; new 0x200 means padding, and the new encryption mask is 0x1400. First scope: format 6/7, strict engine version, compression 0/2/3, combined 0x40, optional info-at-end 0x80; reject old-web 0x100 and unknown bits. Format 7 header alignment is separate from new 0x200.

Blocks retain known 0x40 and compression 0/2/3 without inventing checksum meaning. Nodes accept flags 0/4; AssetBundleDirectoryInfo identifies 4 as SerializedFile, while use of 1 for directories and 2 for deleted entries is unclear. Do not parse objects when opening a container. LoadFromFile's optional caller CRC32 of uncompressed content is neither a block-table CRC nor the 16-byte hash. A nonzero hash16 stays opaque for reads/no-op; changed writes refuse it until its function is established. Exact lengths, EOF and budgets remain required. An independent LZ4 reader/literal writer needs its own grammar and tests, not source ports.

## Existing-container metadata proof

Read-only XP3 metadata_summary and MPK raw/zlib inspection never called read_member/rebuild. The MPK audit prohibited reads outside metadata. All 37 source files retained size, mtime and identity. Metadata is not acceptance of inner editing or game export.

- ATRI: the initial six variant refusals came from two extra zero bytes after each declared info name. Private follow-up resolved the layout without changing the public codec or reading payloads. Of 10,796 records, six had flag 0 and 10,790 had protected flag 0x80000000. No malformed structures were found. Top-level hnfn/subtime were not ported to the writer. The flag alone proves neither the filter algorithm nor statutory effectiveness; protected payload remains excluded, and the current standard codec does not qualify this installation.
- SG0: 10/11 MPK files were accepted as raw/zlib-aligned2048, with 17,726 members and flag 0 only. shader.mpk failed member_name under both modes; no normalization or shader interpretation was attempted.
- Ever17: 20/20 were accepted under both modes, with 17,991 members and flag 0. Scenario and character-set qualification remain outstanding.

## Separate MAGES PNG qualification

Independent image_png.py registers png 1.0.0; plugin 1.2.0 does not change MPK codec versions. Exact config `{"format":"png"}` delegates to public RasterImageCodec without a foreign decoder or new dependency. The wrapper/generated-integration MIT license does not grant rights to game images. W3C PNG Third Edition, 24 June 2025, supplies chunk, CRC and alpha facts. Existing SDK limits, metadata handling and empty/equal no-op rules apply; this is not a blanket claim covering every PNG feature.

Three wrapper cases checked registration, configuration, no-op, pixel/alpha editing, frame ID, CRC and non-PNG rejection; the review read no game images. Separate complete proof decoded all 1,498 SG0 PNGs (709/769/20 in three MPKs) and 85 Ever17 PNGs (25/19/20/7/7/7 in six). Empty/equal no-op was exact, there were zero refusals, and sources remained unchanged. Multiple atlas SDK views are neither animation nor relocation.

Profiles matched exact archive SHA and positive PNG sets, with no hidden skipping of failed PNGs. They pin raw MPK 1.0.0 / png 1.0.0 and are data-only and disabled by default. Two profile and three wrapper tests resolved through the real host without networking. SG0 VNDB v17102 was confirmed; Ever17 remained ambiguous between two works, so its ID was omitted.

Native host flow covered one smallest complete MPK per game: all 20/25 PNG imports, no-op and one-pixel edit/delta reconstruction. This does not establish changed export of all nine MPKs or game-runtime behavior. Temporary payloads were removed and originals stayed unchanged. Scope is PNG-only, excluding SCX, LAY, WebP, character sets, fonts, keys, new transforms and scenario parsing. [Results](GRY2_STATUS.md).

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: 447530](https://store.steampowered.com/app/447530/)
- [Source 2: 648100](https://store.steampowered.com/app/648100/)
- [Source 3: 787480](https://store.steampowered.com/app/787480/)
- [Source 4: 948740](https://store.steampowered.com/app/948740/)
- [Source 5: posts](https://store.steampowered.com/news/posts/?appids=1044620&enddate=1581672021&feed=steam_community_announcements)
- [Source 6: 1989270](https://store.steampowered.com/app/1989270/)
- [Source 7: 413410](https://store.steampowered.com/app/413410/)
- [Source 8: 825630](https://store.steampowered.com/app/825630/)
- [Source 9: 1230140](https://store.steampowered.com/app/1230140/)
- [Source 10: 2392500](https://store.steampowered.com/app/2392500/)
- [Source 11: 802880](https://store.steampowered.com/app/802880/)
- [Source 12: 3418570](https://store.steampowered.com/app/3418570/)
- [Source 13: assetbundles-file-format.html](https://docs.unity3d.com/Manual/assetbundles-file-format.html)
- [Source 14: assetbundles-compression-format.html](https://docs.unity3d.com/Manual/assetbundles-compression-format.html)
- [Source 15: LICENSE](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/LICENSE)
- [Source 16: BundleFile.cs](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/BundleFile.cs)
- [Source 17: SerializedFile.cs](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/SerializedFile.cs)
- [Source 18: LICENSE](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/LICENSE)
- [Source 19: BundleFile.py](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/UnityPy/files/BundleFile.py)
- [Source 20: README.md](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/README.md)
- [Source 21: pyproject.toml](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/pyproject.toml)
- [Source 22: LICENSE](https://github.com/nesrak1/AssetsTools.NET/blob/2d66992b60d583d6d82dd6e278d3946cf5827286/LICENSE)
- [Source 23: AssetBundleFile.cs](https://github.com/nesrak1/AssetsTools.NET/blob/2d66992b60d583d6d82dd6e278d3946cf5827286/AssetTools.NET/Standard/AssetsBundleFileFormat/AssetBundleFile.cs)
- [Source 24: LICENSE.txt](https://github.com/UnderminersTeam/UndertaleModTool/blob/f43e12c445c37d50dc6244caa12ccab232983f3f/LICENSE.txt)
- [Source 25: UndertaleModLib.csproj](https://github.com/UnderminersTeam/UndertaleModTool/blob/f43e12c445c37d50dc6244caa12ccab232983f3f/UndertaleModLib/UndertaleModLib.csproj)
- [Source 26: UndertaleChunkTypes.cs](https://github.com/UnderminersTeam/UndertaleModTool/blob/f43e12c445c37d50dc6244caa12ccab232983f3f/UndertaleModLib/UndertaleChunkTypes.cs)
- [Source 27: UndertaleChunks.cs](https://github.com/UnderminersTeam/UndertaleModTool/blob/f43e12c445c37d50dc6244caa12ccab232983f3f/UndertaleModLib/UndertaleChunks.cs)
- [Source 28: UndertaleIO.cs](https://github.com/UnderminersTeam/UndertaleModTool/blob/f43e12c445c37d50dc6244caa12ccab232983f3f/UndertaleModLib/UndertaleIO.cs)
- [Source 29: n1rv-ann-a-devlog-1-moving-forward](https://sukeban.moe/index.php/2018/10/22/n1rv-ann-a-devlog-1-moving-forward/)
- [Source 30: loader.py](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/renpy/loader.py)
- [Source 31: archiver.rpy](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/launcher/game/archiver.rpy)
- [Source 32: license.html](https://www.renpy.org/doc/html/license.html)
- [Source 33: build.html](https://www.renpy.org/doc/html/build.html#archives)
- [Source 34: dialogue.html](https://www.renpy.org/doc/html/dialogue.html)
- [Source 35: text.html](https://www.renpy.org/doc/html/text.html)
- [Source 36: script.py](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/renpy/script.py)
- [Source 37: BundleFile.py](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/UnityPy/enums/BundleFile.py)
- [Source 38: AssetBundleDirectoryInfo.cs](https://github.com/nesrak1/AssetsTools.NET/blob/2d66992b60d583d6d82dd6e278d3946cf5827286/AssetTools.NET/Standard/AssetsBundleFileFormat/AssetBundleDirectoryInfo.cs)
- [Source 39: AssetBundle.LoadFromFile.html](https://docs.unity3d.com/ScriptReference/AssetBundle.LoadFromFile.html)
- [Source 40: XP3Archive.h](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.h#L70)
- [Source 41: XP3Archive.cpp](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp#L449)
- [Source 42: REC-png-3-20250624](https://www.w3.org/TR/2025/REC-png-3-20250624/)

