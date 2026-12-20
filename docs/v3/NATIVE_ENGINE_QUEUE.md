# Historical native-engine queue and edition inventory

This is a concise record of the **15–18 October 2026** engine program. Its former engine plugins were later archived and replaced. Counts and successful imports below are historical checkpoints, not the current plugin catalog, general engine compatibility or legal clearance. See the [current plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md).

The full journal, including detailed tables, exact local input paths, source links and cleanup logs, is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path. Private test reports and game resources are excluded from distribution.

## Scope and completed checkpoints

At the final 18 October checkpoint, the journal recorded **28 plugin families and 41 read/write profiles**, using SDK 2.17. The prior checkpoint was 24 families and 34 profiles. Controlled host rollout reported readiness and unchanged access to all 43,718 ISLAND entries. This verified file handling and application integration; game execution, fonts, Polish glyph coverage and existing saves remained separate gates.

The retained inventory covered CatSystem2; AdvHD/Will/RIO; KiriKiri/KAG/KAGEX; Unity/NekoNyan; Ren'Py; TyranoScript; NScripter/ONScripter/Ponscripter; Visual Novel Maker; YU-RIS; SakanaGL; SiglusEngine; RealLive; Artemis; BGI; LUCA; minori; CVNS; Circus; SONORO; Softpal; Silky; LiveMaker; QLIE; ShiinaRio; MAGES; Malie; AliceSoft; and Naninovel. Each profile concerned a tested edition, not every game using its family name.

Important edition distinctions were explicit: supplied Aokana was a Unity port, not a BGI test; supplied Steam Summer Pockets REFLECTION BLUE used LUCA/PROTOTYPE PAK, not Siglus; Sakura no Uta Demo used Artemis, not BGI. Product/EXE versions did not define scenario grammar versions. Similar `.ks`, `.arc`, `.cst` or `.mes` extensions did not justify sharing an unverified parser.

## Work batches and specific boundaries

| Batch | Editions and proven file scope | Separate limits retained |
| --- | --- | --- |
| Initial SDK and loose-file work | amehazu/Tyrano V5; Narcissu/Ponscripter; Sunflower Pie/VN Maker; NEKO-NIN/YU-RIS; RicaMode/SakanaGL; earlier ISLAND, If My Heart Had Wings, Aokana and Katawa Shoujo | Active language layers, aliases, font/encoding checks and coherent multi-file exports; initial recognition was not writer acceptance |
| Second wave | Anemoi trial 1.1/Siglus; Tanetsumi Demo/Artemis; OshiRabu Demo/BGI; Steam Summer Pockets RB/LUCA | Explicit transformations and edition-specific protection; no inference from title alone. LUCA proved 97,488 units and 11,068 views from 10,847 CZ resources; 88 MVT and font packages were not exposed as ordinary editable images |
| Nine older trials | Fate; Binary Pot; planetarian; nested Polyphonica; Yume Miru Kusuri; Anonono; Haruoto; Majipuri; true tears | Typed bytecode, native text controls, strict CP932/CP1252 and separate profiles. Damaged source fields and absent scripts stayed preserved/read-only rather than being fabricated |
| Six supplied demos | SONORO/AideDemo; Softpal/Happy Summer; Silky/Shinsou Noise; LiveMaker/Kowafuta FD; QLIE/Happy Live; ShiinaRio/Libra | Complete corpus, mixed text/image exports and normal-host flows were recorded. Shared image bases, frames, archive precedence and protected references remained native constraints |
| Seven later Steam editions | Please Be Happy Demo and TOUCHSTARVED Demo/Naninovel; Evenicle 2 Clinical Trial/AliceSoft; Dies irae/Malie; Iwakura Aria Demo/MAGES; Sakura no Uta Demo/Artemis; WAGAMAMA HIGHSPEC Demo/KiriKiri | Four new families plus two extensions. Recognition of Malie signatures, KiriKiri hashed names/content filters or Unity serialization was only an initial hypothesis until independent corpus/rebuild acceptance |

Individual historical results and failure handling are retained in the [first implementation record](NATIVE_ENGINE_IMPLEMENTATION_PLAN.md), [second wave](NATIVE_ENGINE_SECOND_WAVE_PLAN.md), [third wave](NATIVE_ENGINE_THIRD_WAVE_PLAN.md) and the edition-specific plans in this directory.

Notable integrity rules included preserving exact YPF payload aliases; separating planetarian and its nested Polyphonica data; retaining Fate's malformed source PNG metadata without lowering image validation; protecting Binary Pot's exact-hash malformed instruction; keeping Majipuri font resources read-only; and preserving true tears' 12 missing script references rather than inventing files.

The later demos required equally narrow rules. QLIE retained HashVer1.4, active archive precedence and nonselected image layers. ShiinaRio used an explicitly supplied EXE only as data for its edition-specific protection scheme, retained first-hit/shadowed records and opaque data, and required SDK 2.17 image budgets. These historical implementations do not settle whether access to a newly supplied protected edition is permissible under the current rewrite policy.

## Acceptance method and observed corrections

Each admitted edition required a complete bounded read, byte-identical no-op export, representative text/image edits checked independently, unchanged nonselected resources, normal-host import and a native-format download. A ZIP was transport, not a substitute game format. Unknown structures, unsupported encodings and partial packages failed explicitly; invalid exports preserved the previous ZIP.

Two fresh processes reproduced persistent Numba-cache problems in isolated CRXG, Will/WIPF, BGI and YU-RIS modules. Disabling persistent kernel caching retained the algorithms and formats. Targeted codec and fresh-process tests passed; the large game corpora were **not** rerun for that narrow correction. Evidence was kept separately from the earlier corpus hashes.

Static investigation and isolated application fixtures did not execute game EXEs, DLLs, Lua, installers or scenario code. Original installations were read-only. Font/runtime acceptance was deliberately deferred; strict encoding errors remained errors rather than silent transliteration.

## Material availability and cleanup history

The user's standing instruction was to **never delete or uninstall any copy of ISLAND or If My Heart Had Wings**. That protection remained in force after testing.

Authorized cleanup on 16 October removed eight completed Steam installations through Steam's uninstall mechanism. On 18 October, seven registered Windows uninstallers and eight specifically identified portable directories were removed. Before the latter cleanup, 402 save/configuration/state files totaling 2,669,061 bytes were backed up and hash-verified. Approximately 8.898 GB of game files were removed. Anemoi, both Our Life demos, NEKO-NIN, unexamined games and protected installations were retained as recorded. One separate Majipuri-remnant deletion was rejected by automatic approval review and was not retried through another method.

Historical reports/code remained available, but fresh full-corpus tests of removed editions require the user to supply the sources again. These are past operations, not instructions to delete present files. Private evidence is under `.artifacts/game-removal-2026-10-16/`, `.artifacts/game-removal-2026-10-18/`, the dated engine-queue directories and each edition's test directory.

At that checkpoint, Majiro ARC/MJO and RCT/RC8 were suggested as additional coverage requiring actual input material. This was a format-coverage suggestion, not a market-share ranking or a declaration that any unsupported engine was already implemented.
