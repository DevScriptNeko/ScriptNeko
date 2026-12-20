# Remaining gates: Nonary, AGES, SDAT and FPD

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Source checkpoint: 22 October 2026. This supplements [legal/provenance policy](LEGAL_AND_SOURCES.md), not whole-game support. Tool licenses cover code, not game content/every protection-related operation. XOR or extensions alone do not establish effective protection; assess function, variant and basis for the specific action. An unverified format needs more research, not automatic prohibition. No referenced implementations, keys or assets were copied and no tools executed.

## 7: The Nonary Games, 477741/1784664

The primary tool-author source is [ZeroEscapeRE b425b859](https://github.com/KerJoe/ZeroEscapeRE/tree/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf). [README](https://github.com/KerJoe/ZeroEscapeRE/blob/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf/README.md) targets VLR, not 999. [bindot.py](https://github.com/KerJoe/ZeroEscapeRE/blob/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf/bindot/bindot.py) has KerJoe 2023/GPL-3.0-or-later, matching the [license](https://github.com/KerJoe/ZeroEscapeRE/blob/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf/LICENSE.txt).

Outer BinDot transforms signature/header/metadata, with name hashes, size/offset/member-key data and transformed payload reads. No local BIN indexing path without this layer is established. Do not port constants/algorithm or mistake family identity for protective-purpose assessment.

Separate [pack.py](https://github.com/KerJoe/ZeroEscapeRE/blob/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf/pack/pack.py), also GPL-3.0-or-later, describes clear inner PACK with data offset, count, length, compression flag and ASCII name. An independent raw-only container preserving compressed opaque members is possible; custom compression needs its own gate.

Next: specify PACK/generated fixtures independently. Actual ze1_data.bin/ze2_data*.bin need variant identification and documented transformation purpose/authority. No Lua decompilation/debug workflow. PACK alone is not a working profile for these BIN files.

## 10: Muv-Luv Alternative, 802891/18699247

PE identifies AGES 7.0. [GARbro ArcRIO.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/rUGP/ArcRIO.cs), morkt 2016/MIT and [root license](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/LICENSE), is independent tool research, not publisher specification.

It separates direct object RIO from companion-ICI variants. The latter rebuilds ICI and reads transformed catalog/encoded class names/offsets/sizes; this is not a flat raw table. Clear RIO has a different signature/object-graph serialization and no source writer. Compatibility with local AGES 7 / `.rio.002` / `.003` / `.ruo1` is unproven.

Next: establish headers, companion roles, volume order and object lengths. A clear-RIO synthetic implementation requires a complete serialization spec and cannot claim this installation. ICI/address/class transforms remain unresolved. No hooks, EXE patches or binary decoders. CRsa/CVmFunc scripts/images are separate inner formats, not automatic consequences of opening a catalog.

## 13: Utawarerumono Mask of Truth, 1151441/6086446

A narrower primary source is [scientificworld's GARbro-Mod commit d2882f03](https://github.com/scientificworld/GARbro-Mod/commit/d2882f03b8ffa0094e5a289e2a3a27425dbac647), adding Steam SDAT on 16 April 2026. [ArcSDAT.cs](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/ArcFormats/Leaf/ArcSDAT.cs) and [root license](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/LICENSE) are MIT. Commit author is scientificworld while file copyright says morkt 2026; retain both facts without resolving the discrepancy or adapting code.

This variant has clear Filename/Pack sections, NUL-terminated UTF-8 names, 32-bit LE offsets/sizes and 8-byte section alignment. Source maps direct member spans without decoding/transforms. Local Filename-with-spaces header matches a candidate; full bounds need index validation. Members are separate formats.

Approved next step was independent raw `vn_aquaplus_container`, synthetic tests then local index metadata/small no-op, without TEX/scenario decompression. This does not depend on [AquaPlusEditor](https://github.com/marcussacana/AquaPlusEditor/tree/ce068288217e287da62d7e6a38300a56b290b238), its unqualified binary SDATA_DEC.exe or EXE-patching workflow. Do not identify this SDAT as Nintendo DS/NPD by extension.

Pilot outcome: independent outer codec/generated tests. Eight of nine local archives admitted; Exi_UT2 rejected for normalized-name collisions without exposing names. SE_OnMemory.sdat, 622,112 bytes, passed exact in-memory no-op with unchanged original hash. No member format decoded or game written; no dialogue/image support was declared. Private aggregate: `sdat-metadata-summary.json`; package README retains limits.

## 16: Fate/stay night REMASTERED, 2396981/21606370

[FatePackageManager 080c2cac](https://github.com/DaZombieKiller/FatePackageManager/tree/080c2cac36391e2d2de473f8f8a841b08cf752dc), [MIT Benjamin Moir 2024](https://github.com/DaZombieKiller/FatePackageManager/blob/080c2cac36391e2d2de473f8f8a841b08cf752dc/LICENSE.md). [PackFile.cs](https://github.com/DaZombieKiller/FatePackageManager/blob/080c2cac36391e2d2de473f8f8a841b08cf752dc/PackFile.cs) describes clear fixed `0x38` header: FPD plus NUL, version, count, data start, big-endian fields. Version 2 is associated with PC/Switch but variant differences are incomplete.

Descriptors, name buffer/member data pass through XOR; names/some members additionally use zlib. Header alone exposes neither member bounds nor names. [Program.cs](https://github.com/DaZombieKiller/FatePackageManager/blob/080c2cac36391e2d2de473f8f8a841b08cf752dc/Program.cs) derives transform material from embedded Scrambler, not zlib-standard facts. Keys/Scrambler were not admitted.

Next: independently validate clear header/whole-file bounds without transforming. Full codec needs XOR purpose, helper-material provenance and basis for the action; MIT is insufficient. Scenario/images need separate specs. Do not invent editing profiles from FPD magic or prohibit the entire format solely because XOR exists.

## Publication gate

Before coding, record exact variant/field subset, memory/offset bounds, unknown-flag policy and fixture provenance. Tests prove original-data roundtrip, malformed rejection and opaque preservation. Local index reports include only aggregates/hashes, not assets/scenario names/game text in public tests. Each transform and each patch/content publication has a separate decision. Nothing here guarantees every use's legality or native runtime compatibility.
