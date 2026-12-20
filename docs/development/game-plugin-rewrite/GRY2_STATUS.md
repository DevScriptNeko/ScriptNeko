# Second collection: qualified scopes and results

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. All **12 folders / 12 local builds** in `D:\Gry2` were checked: **29,353 filenames**. This continues the [first collection](STATUS.md), following the [plan](GRY2_PLAN.md) and [source gates](GRY2_SOURCE_GATES.md). Folder numbers prove neither storefront nor edition identity. Profile catalogs leave distribution `unknown` without independent confirmation.

No games were executed, installed files replaced or assets published. Container reading, text-source editing, image writing and runtime acceptance are separate scopes. No edition has complete running-game qualification. Private trials remain outside distribution in `.artifacts/game-plugin-rewrite-gry2-20261022/`; public tests use generated data.

## Edition matrix

| # | Folder/build and game | Confirmed scope | Boundary / remaining work |
| --- | --- | --- | --- |
| 1 | `413411/1312478` — Danganronpa: Trigger Happy Havoc | AGAR 1.1, four catalogs. Separate terminal-offset LIN2 variant: 1,871 direct LIN files, 19,320 simple fragments. Every no-op and equal-byte edit/reparse in 1,402 files passed in RAM. Profile and complete host import/edit/export/delta added; all 3,075 rebuilt-WAD members checked. | Fixed-length UTF-16LE only; no instruction relocation, role inference, images or runtime qualification. Direct LIN, not nested PAK. |
| 2 | `447531/2446240` — VA-11 HALL-A | New independent clear-script parser: 24 EN files, 25,483 fragments. All no-ops exact; longer/empty edits passed reparse. JSON profile and complete host import/export/delta confirmed. | Nineteen unknown-syntax lines stay opaque. Tags, `#`, speaker decorations and line endings preserved. No FORM/data.win/bytecode, fonts, automatic wrapping or runtime qualification. |
| 3 | `648101/4422698` — Raging Loop | Profile for 1,650 loose images: 1,378 PNG and 272 JPEG. Every decode and empty/equal-view no-op passed. Host checked with PNG/JPEG; PNG edit and delta reconstruction passed. VNDB `v21289`. | JPEG admits only exactly representable changes, refusing others. No dialogue/native Unity objects. No UnityFS found among examined candidates. |
| 4 | `787481/20282248` — Phoenix Wright: Ace Attorney Trilogy | Complete candidate census found two actual UnityFS files. One passed read/no-op: 55,094,872 source bytes / 55,493,752 bytes in two nodes. | The second exceeds 256 MiB per node. The other 6,566 candidate filenames lack UnityFS magic. Unknown `.unity3d`, MDT/MH/CHO and SerializedFile prefixes remain opaque. Do not infer MT Framework/GMD compatibility from another game. |
| 5 | `802881/10364493` — Muv-Luv | AGES/RIO/ICI inventory; no old-plugin code admitted. | Same unresolved family as Alternative, not an identical variant of another `Rio.arc`. Structures and transformation functions remain unresolved. |
| 6 | `825631/12814074` — STEINS;GATE 0 | Ten of 11 MPK pass complete metadata validation, with 17,726 raw records. Separate profile for 1,498 PNG in three MPK: all decode/empty/equal-view no-op passed. Host import/edit/export/delta checked with the complete smallest MPK (20 images). VNDB `v17102`. | `shader.mpk` rejects nonportable names. SCX/SC3, character tables, DDS/LAY, fonts and runtime remain outside support. |
| 7 | `948741/4031380` — AI: The Somnium Files | **2,198/2,206 actual UnityFS containers** pass metadata validation without node reads. Standard raw/LZ4 with strict versions/flags. Small sources passed read/no-op; generated replacement in a RAM copy passed. | Eight exceed the SDK's 256 MiB node limit. SerializedFile, TextAsset and bundled textures remain opaque. No profile implying ready dialogue/image support. |
| 8 | `1044621/8558037` — Aokana — Four Rhythms Across the Blue | Unity 2018.2.19 edition, not BGI. Two of four UnityFS pass metadata preflight; a small bundle passed reading/exact no-op. | Two nodes exceed 256 MiB. Eleven DAT have unknown prefixes, without transformations or text/texture parsing. |
| 9 | `1230141/7599887` — ATRI -My Dear Moments- | Metadata only for six XP3: 10,796 records, including 10,790 with `TVP_XP3_FILE_PROTECTED`. An additional trailing UTF-16 zero in `info` explains the earlier layout refusal. | Protected payloads were not read; no filter/profile added. The flag alone establishes neither algorithm nor protection effectiveness. This layer remains excluded under policy; `.sig` signatures untouched. |
| 10 | `1989271/20449401` — Slay the Princess | Independent RPA 3.0 with bounded index-data VM, no Python unpickle: 8,211 records; complete **7,537,682,380-byte** streaming no-op exact. Separate clear RPY 8.0.3 parser: 149 file no-ops, 100 files with edits/empty targets in RAM. | Ren'Py selects compiled RPYC from archives, so packed-RPY edits alone do not guarantee runtime effect. No decompiler, marshal/AST, code execution or misleading translation profile. `characters:[]` yields only 178 native + 2,236 Polish units, not all dialogue. |
| 11 | `2392501/18121027` — Ever17 — The Out of Infinity | All 20 MPK / 17,991 raw records pass metadata validation. Separate profile for 85 PNG in six MPK: every decode/empty/equal-view no-op passed. Host import/edit/export/delta checked with the complete smallest MPK (25 images). | Inherited CHAOS;CHILD PE name was not accepted as title evidence. MSB/SCX, MVL, 1,180 WebP and runtime are unqualified for this edition. VNDB ID omitted because attribution to two distinct Ever17 entries remains unresolved. |
| 12 | `3418571/22108909` — Summer Pockets REFLECTION BLUE | PE x64 1.4.2.1. LUCA 1.2.0 / profile 1.1.0: **10,847/10,847 recognized CZ images decoded**, **421 scripts / 97,252 EN fields**. Two recipes: complete CZ/SCRIPT preview without export, and limited native SCRIPT/308 MOVCG image writing. See [current scope/evidence](SUMMER_POCKETS_CURRENT_STATUS.md). | Complete native game export remains unavailable: other PAK descriptors, variable-length text relocation and SCRIPT controls are unresolved. Six other SCRIPT members remain uninterpreted. No complete actual-host import or runtime test. Originals unchanged; fonts/movies excluded. |

## Verified host flows

`native-host-verification.json` covers all 24 VA-11 HALL-A sources; Raging Loop's selected smallest PNG/JPEG after separately qualifying all 1,650 files; and the complete smallest STEINS;GATE 0/Ever17 PNG MPK files (20/25 images). No-op preserves exact digests, one edit changes one source, others remain identical, and deltas reconstruct outputs. Originals remained unchanged, working copies were removed, and no model/network calls ran.

`dr1-host-verification.json` covers the complete **1,306,210,055-byte WAD**, imported through actual `PluginManager` and current workspace APIs. No-op is exact; one equal-byte LIN edit changes exactly one member; all 3,075 output members were checked. A **24,220,380-byte** `sn-block-delta-gzip-v2` delta reconstructs the exact SHA-256 of the **1,306,230,067-byte** output WAD. This measures the current general host matcher, not the smallest theoretically possible patch. The source retained its full SHA; copies/delta were removed after workspace-path verification. Full flow: **326.88 seconds**.

`unityfs-small-smoke.json` covers four AI/Aokana containers: 25,770,205 source bytes and 53,128,036 bytes across ten nodes read into SHA-256 sinks. Every no-op is exact. A generated-byte edit in a small RAM copy preserves other nodes and encoded original blocks. This proves container behavior, not Unity-object semantics or game runtime.

New formats have bounded work/time, data and decompression, unknown-flag refusals, source-mutation tests and forged-derived-snapshot checks. RPA rejects executable pickle instructions, constructors, aliases/cycles and unsupported segments. UnityFS distinguishes large streamed raw data from small LZ4 blocks; raw movies did not justify increasing LZ4 allocation limits.

Package licenses cover original code or recipe data only, granting no rights to distribute translations/game resources. Unresolved scopes are listed explicitly rather than claiming complete compatibility or a legal guarantee.

## Ren'Py: transport and source editing are separate proofs

`rpa3-stream-smoke.json` reads three small members as opaque bytes, without image interpretation, then streams the entire **7,537,682,380-byte** archive to a SHA-256 sink. Output/source digests match; repeated full source hashing is unchanged. No archive copy, translated RPY, image or executable game edition was saved.

The [RPY source-editing gate](RPY_SOURCE_EDITING_FACTS.md) documents exact dialect 8.0.3, loader rules and the independent parser. With an explicitly empty character-ID list, 77 native and 72 Polish RPY files yield **178 + 2,236 units** without guessing speakers. All 149 preserve no-op; each of 100 nonempty files passed an edit, empty target, subsequent-key checks and unchanged bytes outside the literal in RAM. This justifies neither a runtime-effect profile nor RPYC decompilation.

## Collection checks before renewed Summer investigation

- **373 new-codec/profile tests + 79 host checks = 452 passes**, covering packaging, bindings, preflight, bundles, starter, catalog, VNDB and edition metadata. Ruff, TypeScript boundaries and catalog consistency passed.
- Source registry: **32 manifests** — 15 engine packages, nine data packages with ten profiles, eight retained utility plugins. All 24 new packages remain disabled by default; former 28 remain excluded.
- Local packages: **24 ZIPs / 132 files / 4,748,983 bytes**, each statically inspected and compared with exact sources without plugin execution. Nothing published. Directory: `.artifacts/game-plugin-rewrite-gry2-20261022/plugin-packages-verified-20261022/`.
- Source allowlist: **2,453 files / 26 LICENSE paths**, excluding `reference/` and `.artifacts/`; not a user-data package.
- Server `127.0.0.1:20134` was stopped during final checks. Connection refusal occurred before login/restart request; no live HTTP registry refresh was confirmed. Direct-host checks validated manifests/catalogs for discovery on the next application start. No tunnel/model started.

AGAR canonical validation was optimized while retaining fresh structural-field reads and complete private-record comparisons. At most two immutable cache entries share a 32 MiB budget, keyed by exact metadata bytes, configuration and size rather than stream identity or hash alone. A reproduced shorter-index/same-file-size regression was fixed; reading never exceeds current metadata bounds.

## Summer: replacement files and LUCA 1.0.1

New files supplied on 22 October triggered fresh inspection of build `22108909`: **58 files / 10,611,324,266 bytes**. The EXE has valid MZ/PE x64, SummerPockets REFLECTION BLUE title and version 1.4.2.1. All 18 non-font PAK files have nonzero prefixes, superseding the prior zero-prefix selection. This is not complete payload-integrity proof. Bodies of 20 font archives were not read.

Bounded metadata covers **56,233 records/names and 39 additional descriptors**. Directory/span bounds are consistent in 18/18 files without member overlap. Additional table functions, especially 11/8 in every PAK, were then unresolved. Comparisons of two small tables against sizes, offsets, IDs, name CRC32/Adler32 and FILETIME range were inconclusive, not identification of another algorithm. No member bodies/transforms, new writer or profile were admitted at that stage. See the [Summer gate](SUMMER_POCKETS_SOURCE_GATE.md).

Separately, the existing clear LUCA variant gained refusal of nonempty/mispositioned outputs, detection of same-file handle aliases, strict derived-snapshot types, cancellation preservation and detection of substituted data previously classified equal. Generated fixtures reproduced the cases. Package **1.0.1** retains codec **1.0.0**, existing configuration and minSDK **2.20.0**; it does not qualify new Summer archives.

That checkpoint recorded **22 LUCA tests**, independent review and public SDK harness passing; **380 component + 79 host = 459 passes**, Ruff/catalogs/manifests passing. Registry remained 32 manifests/ten profiles. The new LUCA ZIP passed static inspection in `.artifacts/game-plugin-rewrite-summer-20261022/plugin-packages-verified-20261022/`. The preceding 24 ZIPs remain earlier snapshots without this fix. Nothing published or installed-game files changed.

## Summer: deeper metadata research and LUCA 1.1.0

Further research established table 11/8 as **XXH64 (seed 0) of raw member bytes, little-endian**. Complete confirmation covered **18/18 archives, 56,232/56,232 nonempty members and 8,298,065,950 bytes**. The sole empty record uses offset 0/length 0/checksum 0, distinct from standard XXH64 of empty bytes. Repeated metadata/source-identity checks passed. Data was not decoded, uploaded or saved; fonts stayed excluded.

New `luca-pak-xxh64-v1` admits only one 11/8 descriptor and flags 6 with proven names/checksum layout. Five such archives pass payload-free inspection: **870 records, 869 ordinary checksums and one empty placeholder**. Reading verifies checksum; writing verifies source and actual copied bytes, then updates changed offset/length/checksum slots. Actual PARAM/SCRIPT tests proved byte-exact no-op, two generated replacements per archive, all **433 rereads** and unchanged metadata/sources. This is not translated-scenario or runtime certification.

A separate actual PAK with 2048-byte blocks passed no-op, aligned RAM replacement and **41 rereads**. The empty sentinel and 40 unchanged records stayed exact, as did full source SHA-256. Total for three local write proofs: **474 records**.

Optional 12-byte records copied CZ bytes 24..27 in 72/72 samples and bytes 28..31 in 45/45 where inside the declared header. Source G2 calls them paired little-endian uint16 bounds/offsets; engine meaning and other table types still needed proof. The seven-byte gap is terminated text, not zero padding. See [tables/prefixes](SUMMER_POCKETS_TABLE_ANALYSIS.md) and [primary sources](SUMMER_POCKETS_DEEP_SOURCE_FACTS.md).

Checks: **46 LUCA tests**, independent review, public SDK harness and actual container proofs passed. **404 component + 79 host = 483 passes**; Ruff, 32 manifests/ten profiles passed. Allowlist: **2,460 files / 26 LICENSE paths**, excluding reference/artifacts. Local LUCA **1.1.0** ZIP (**six files / 34,894 bytes**) passed static inspection in `.artifacts/game-plugin-rewrite-summer-deep-20261022/plugin-packages-final-20261022/`. Older ZIPs remain snapshots; nothing published.

## Summer: complete recognized CZ/SCRIPT reading and LUCA 1.2.0

This stage supersedes the earlier container-only limit. All **10,847 recognized CZ images** from ten non-font archives were decoded: 10,656 in the complete scan, 190 tag-248 variants in separate public-codec proofs and one 6144 × 7680 atlas. Exact member identities join these disjoint sets, leaving zero recognized images uncovered. Total: **7,593,343,056 pixels**.

SCRIPT exposes **421 scripts / 97,252 EN fields**: **96,751 simple fields** permit writes only at unchanged encoded byte length; **501 control-bearing fields** stay read-only. Six other SCRIPT members remain uninterpreted. JP/CN fields were checked separately.

Two explicit profiles provide complete recognized CZ/SCRIPT preview with native export blocked, or limited SCRIPT/308 MOVCG image writing. All **308** images passed read, no-op and reread after PAK rebuild; three generated edits cover different color depths. This does not complete other-container writing, text relocation, full actual-host import or game runtime qualification.

Final checks: **556 passes (477 component + 79 host)**, including 111 LUCA and eight Summer-recipe tests; Ruff, 33 manifests/12 profiles passed. `vn_luca-1.2.0.zip` and `profile_summer_pockets_rb-1.1.0.zip` contain **14 files / 150,632 bytes**, statically inspected and compared to current sources in `.artifacts/game-plugin-rewrite-summer-inner-20261022/plugin-packages-final-20261022/`. Packages remain disabled by default. Nothing was published or installed-game files changed. See the [complete current status](SUMMER_POCKETS_CURRENT_STATUS.md).
