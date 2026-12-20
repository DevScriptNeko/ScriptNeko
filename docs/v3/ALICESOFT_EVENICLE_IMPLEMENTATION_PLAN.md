# AliceSoft / Evenicle 2 Clinical Trial Edition — historical record

This summarizes the former implementation journal. Those engine packages were later archived/replaced; this is not the current support declaration. See [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md). The complete original is retained in the maintainer's `reference/documentation-history/2026-10-26/original-documentation.zip`.

## Edition and implemented scope

The tested Steam edition used AI2/AIN14.0, ASRA, AFA3, QNT2, DCF1, 64-byte-header FLAT, and EXTF1, through Plugin API 2/SDK 2.16. No game EXE, DLL, VM, or extractor executed.

- AFA3 preserved bit-index names/order/IDs, original data regions, and untouched payloads; edits appended data and changed only offset/size fields.
- AIN plus AliceStart.ini used a typed reader covering 273 permitted instruction kinds, references, and address boundaries. All 109455 MSG1 entries, including empty entries, were partitioned into four native tables of at most 30000 global IDs, without raising SDK limits.
- Literal editing exposed 451 confirmed screen arguments across 34 interfaces, bound to normalized function hashes. STR0 copy-on-write changed only confirmed S_PUSH operands. SLIT2 bound addresses/CODE while excluding physical STR0 IDs; widths, aliases, resources, and addresses remained protected.
- Typed EX/PACTEX handling exposed 4063 main-EX properties and 3474 fields across 254 PACTEX resources, preserving keys/indexes/unknown strings.
- QNT retained predictor, alpha, hidden RGB, odd-dimension padding. FLAT variants 7/8/11/13/15 retained timelines/animation/atlas metadata. QNT/DCF groups gave each frame one owner; base edits materialized dependent overlays when needed to preserve untouched pixels.

The profile covered 12 containers/13 physical files, 7732 AFA members, 3165 assets/groups, and 3477 frames: 1415 QNT3D, 1582 CG assets including 69 groups/360 frames, and 168 FLAT assets/189 frames. Audio/models/shaders/fonts/film passed through.

## Evidence and unresolved limits

Twenty-five targeted tests and full corpus no-op/edit checks passed. A separate grouped-image replay checked 138 edits across 69 QNT/DCF groups and hashes of all 1873 CG payloads. Full-host import exposed 117443 units; all 13 files/ZIP were byte-identical without edits. Four text edits and three image edits were re-read natively; CP932 refusal was atomic. Source SHA-256/size/mtime remained unchanged.

The host-proof finalizer separately hit WinError32 because a helper retained a partially consumed SQLite cursor. The helper was fixed/tested with generated Windows data; the full host was not rerun or retroactively relabeled. Private evidence: `.artifacts/alicesoft-tests/` corpus-acceptance, groups-acceptance, reference-receipts, host-proof reports.

Strict CP932 rejected unsupported characters, including some Polish letters. AJP JPEG RGB required exact representability; alpha edits retained original JPEG bytes. Fonts, layout, and running-game behavior were not certified. The earlier AFA3 MIT port retained GARbro notices; GPL libsys4 documentation supplied format facts, without copied/linked GPL implementation. That historical provenance is not authorization or a substitute for the new independent-implementation review. Steam sources and ISLAND/IMHHW were untouched.
