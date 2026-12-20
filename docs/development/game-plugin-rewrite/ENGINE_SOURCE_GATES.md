# Source gates for 16 editions

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. Installation order/identity comes from [Inventory](INVENTORY.md). This is a research matrix, not game support/runtime acceptance. This initial gate read no game scripts/images and copied no tool implementation. Later narrower findings have separate dated documents. [Legal/source policy](LEGAL_AND_SOURCES.md).

Codes classify a **specific scope**, never an entire engine's legality:

- S: enough sources to independently design the stated standard subset/generated tests; actual edition still needs qualification.
- R: source candidate found; files, variant, provenance and applicable terms need tracing before implementation.
- T: transformation purpose unresolved; reversing that layer is excluded pending clarification.
- L: rights/license for some candidate material not established; copying/bundling excluded, not independent format research.

Missing specification here does not prove none exists. Tool licensing grants no game rights and does not decide whether a layer is compression, representation, encryption or circumvention.

## Edition queue

| # | Folder/title | Initial gate and next admitted scope |
| --- | --- | --- |
| 1 |303311 Fata Morgana | S KIRI/ZLIB; R inner formats. Standard XP3 rejecting protected flags/filters; KAG only after actual grammar proof. |
| 2 |310364 Higurashi Ch.1 | S UNITY/PNG/text; R MG grammar. Loose StreamingAssets/Scripts TXT first; container/MG compile separate. No UnityDataTools code reuse. |
| 3 |324161 CLANNAD | R RLVM/G00/GAN. RealLive despite Siglus-named EXE; specify Seen.txt/Gameexe.ini and assess transforms separately. |
| 4 |406551 Umineko Questions | S clear UTF-8 PON; R NSA/codecs. Preserve commands in 0.utf after dialect proof; exclude key tables/unreviewed extensions. |
| 5 |412831 STEINS; GATE | R MAGES. MPK separate from SC3/SCX/MSB, local edition/fonts/character tables unproven. |
| 6 |413421 Danganronpa 2 | R SPIRAL/attribution chain. AGAR WAD differs from Doom; separate LIN/PAK/images, never use translation-project scripts as fixtures. |
| 7 |477741 Nonary | R ZERO, T local BIN layers. Separate 999/VLR; ZERO targets VLR. Headers/variants first, without decompilers/tool execution. |
| 8 |635941 Little Busters English | R LBEE, L LB_REPACK. LUCA is a tool-documentation candidate, not proof from PAK alone; separate PAK/bytecode/CZ. Exclude bundled original archives. |
| 9 |658621 Wonderful Everyday | R GARbro, T inner layers. ARC20 signature establishes container candidate, not DSC/CBG/BSE semantics/operation rights. |
| 10 |802891 Muv-Luv Alternative | R GARbro, T RIO/ICI/RUO. PE says AGES 7; never assume ShiinaRio/other RIO compatibility. No hooks/EXE patches/binary decoder copying. |
| 11 |804701 Fata Morgana Requiem | S KIRI/ZLIB, R members. Shared limited XP3 codec but separate edition match; loose JPEG gives neither asset rights nor inner-format proof. |
| 12 |970571 CHAOS; CHILD | R MAGES. Shared MPK signature supports container research, not identical text grammar/opcodes/character tables. |
| 13 |1151441 Mask of Truth | L AQUA, T SDAT/TEX variants at initial review. Clear prefix does not qualify payload; no decryption/EXE-patching workflow. Later raw-SDAT gate is separate. |
| 14 |1158851 Great Ace Attorney | R/L TURNABOUT, S standalone ZLIB. ARC/GMD/TEX remain custom; loose GMD can be researched separately; do not assume PC=3DS. |
| 15 |2052411 Witch on the Holy Night | L MAHOYO, R HFA. HUNEXGGEFA10 identifies family; independent container then separate inner formats, not unpacker availability as permission. |
| 16 |2396981 Fate REMASTERED | R FPM, T FPD layers. MIT tool does not qualify every reverse transform; exclude external keys/scripts/game code. |

## Reviewed author sources

Pinned links below retain exact repositories/files/licenses. These are authors' primary declarations/code, not publisher specs except KIRI/PON/UNITY. A pin identifies inspected material, not a complete per-file audit. No implementation/fixture was admitted during this initial matrix.

| ID | License/provenance finding and use |
| --- | --- |
| KIRI | krkrz fd5c4baa: original engine BSD 3-clause-style terms; LICENSE also includes dependencies. Standard XP3 facts only, not custom filters/assets. |
| ZLIB | RFC 1950/1951 public zlib/DEFLATE specs; use reviewed runtime standard libraries. No qualification of arbitrary custom LZSS. |
| UNITY | Official AssetBundle/compression docs describe LZMA/LZ4/raw. UnityDataTools db19dffb has Unity Companion License for Unity-dependent projects; not adopted into independent parser. Current docs do not prove every Unity 5.2 structure. |
| PON | Sekai 4f887b86 COPYING GPLv2; file notices must be checked before reuse. MANUAL is marked old/moving to manpages; bind actual dialect/NSA to WH fork. |
| RLVM | e38cda77 declares GPLv3-or-later. Independent interpreter's title list does not qualify this CLANNAD build. Source identification only. |
| MAGES | sc3tools 2945fe1a, MIT; impacto 914fae7c, ISC. Root licenses reviewed; exact files/notices/format/table origins still needed. No patches/game data/fonts admitted. |
| SPIRAL | f43cfdc8, GPLv3; format notes attribute earlier researchers, including WAD/HLMWadExplorer. Trace that chain; do not claim all facts as new discoveries or copy code into another license. |
| ZERO | b425b859, GPLv3; VLR focus/no 999 plan. Lua decompile/debug workflow excluded; root license alone does not settle helper/data provenance. |
| LBEE | lbee-utils mirror 69a23870 README declares GPLv3/codec origins; exact license/upstream still needs review. No logo/other bundled material. |
| LB_REPACK | b4da9adb: no established license; README says original Steam/Switch SCRIPT.PAK included. No archives/scripts/code downloaded/adopted. |
| GARBRO | b09ee457 root MIT reviewed; per-module provenance, scheme DBs/keys still separate. No old ScriptNeko/GARbro code copied. |
| FPM |080c2cac MIT reviewed; FPD purpose/helper provenance separate. No keys/game files fetched. |
| MAHOYO | mahoyo_tools 2d3f47c8: license not found in inspected index; not a claim every file lacks a license. Per-file review required before adaptation. |
| TURNABOUT | c266761e: no established license in inspected index; ARC/GMD/TEX/platform provenance requires review. No code/samples adopted. |
| AQUA | ce068288: no established license in inspected index; README decryption/EXE changes excluded. Other edition statements do not qualify local SDAT. |

## Closing a specific implementation gate

Before another module, record exact source files, admitted behavioral facts, independent specification provenance, excluded variants and generated fixtures. Every transformation has a separate functional decision. Profiles become supported only after their exact variant tests; synthetic roundtrip alone is not game acceptance. Independent DTOs, import/export planning, container bounds and standard codecs can proceed without game contents/keys.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: fd5c4baa6a2ef5978db1bd043634351f48667daf](https://github.com/krkrz/krkrz/tree/fd5c4baa6a2ef5978db1bd043634351f48667daf)
- [Source 2: LICENSE](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/LICENSE)
- [Source 3: XP3Archive.cpp](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp)
- [Source 4: Xp3Tool](https://wamsoft.github.io/krkrz_dev/guide/Xp3Tool/)
- [Source 5: rfc1950](https://www.rfc-editor.org/info/rfc1950/)
- [Source 6: rfc1951](https://www.rfc-editor.org/info/rfc1951/)
- [Source 7: assetbundles-file-format.html](https://docs.unity3d.com/Manual/assetbundles-file-format.html)
- [Source 8: compression-format](https://docs.unity.com/en-us/engine/7000.0/manual/assets-and-media/assets-managing-runtime/assetbundles-section/creating/compression-format)
- [Source 9: LICENSE.md](https://github.com/Unity-Technologies/UnityDataTools/blob/db19dffbf40008e3a61e7566a5ddd6888eb68717/LICENSE.md)
- [Source 10: 4f887b86be6dc3e232a20a0527d6264924641bdb](https://github.com/sekaiproject/ponscripter-fork/tree/4f887b86be6dc3e232a20a0527d6264924641bdb)
- [Source 11: COPYING](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/COPYING)
- [Source 12: MANUAL](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/MANUAL)
- [Source 13: onscripter_en.html](https://ogapee.github.io/www/onscripter_en.html)
- [Source 14: e38cda7783dc67539ce27901596ed93a2bb5c826](https://github.com/eglaysher/rlvm/tree/e38cda7783dc67539ce27901596ed93a2bb5c826)
- [Source 15: LICENSE.txt](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/LICENSE.txt)
- [Source 16: README.md](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/README.md)
- [Source 17: 2945fe1a65e9e69c9c39eabcf729fd3895c4998f](https://github.com/CommitteeOfZero/sc3tools/tree/2945fe1a65e9e69c9c39eabcf729fd3895c4998f)
- [Source 18: LICENSE](https://github.com/CommitteeOfZero/sc3tools/blob/2945fe1a65e9e69c9c39eabcf729fd3895c4998f/LICENSE)
- [Source 19: 914fae7cbb9583f8aa231569a03aab27d8c042f8](https://github.com/CommitteeOfZero/impacto/tree/914fae7cbb9583f8aa231569a03aab27d8c042f8)
- [Source 20: LICENSE](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/LICENSE)
- [Source 21: f43cfdc845deabaecfc1183a16f77370faf8ec60](https://github.com/SpiralFramework/Spiral/tree/f43cfdc845deabaecfc1183a16f77370faf8ec60)
- [Source 22: LICENSE](https://github.com/SpiralFramework/Spiral/blob/f43cfdc845deabaecfc1183a16f77370faf8ec60/LICENSE)
- [Source 23: Formats.md](https://github.com/SpiralFramework/Spiral/blob/f43cfdc845deabaecfc1183a16f77370faf8ec60/Formats.md)
- [Source 24: b425b859b9c5ec20ad60a2eceb372624b2e1e8cf](https://github.com/KerJoe/ZeroEscapeRE/tree/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf)
- [Source 25: LICENSE.txt](https://github.com/KerJoe/ZeroEscapeRE/blob/b425b859b9c5ec20ad60a2eceb372624b2e1e8cf/LICENSE.txt)
- [Source 26: 69a238702a83690a4da53fb8611206b496fdd150](https://github.com/G2-Games/lbee-utils/tree/69a238702a83690a4da53fb8611206b496fdd150)
- [Source 27: README.md](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/README.md)
- [Source 28: lbee-utils](https://codeberg.org/g2_games/lbee-utils)
- [Source 29: b4da9adb769f2298ba7463040322593c2e1fd4e0](https://github.com/thedanill/LB_repack/tree/b4da9adb769f2298ba7463040322593c2e1fd4e0)
- [Source 30: README.md](https://github.com/thedanill/LB_repack/blob/b4da9adb769f2298ba7463040322593c2e1fd4e0/README.md)
- [Source 31: b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0](https://github.com/morkt/GARbro/tree/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0)
- [Source 32: LICENSE](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/LICENSE)
- [Source 33: 080c2cac36391e2d2de473f8f8a841b08cf752dc](https://github.com/DaZombieKiller/FatePackageManager/tree/080c2cac36391e2d2de473f8f8a841b08cf752dc)
- [Source 34: LICENSE.md](https://github.com/DaZombieKiller/FatePackageManager/blob/080c2cac36391e2d2de473f8f8a841b08cf752dc/LICENSE.md)
- [Source 35: 2d3f47c8cc3c31ad1f5d4c62b1726ce460331ae2](https://github.com/loicfrance/mahoyo_tools/tree/2d3f47c8cc3c31ad1f5d4c62b1726ce460331ae2)
- [Source 36: c266761ed3ad0b01225e3fba8f2d72dd948b8932](https://github.com/FrozenFish24/TurnaboutTools/tree/c266761ed3ad0b01225e3fba8f2d72dd948b8932)
- [Source 37: ce068288217e287da62d7e6a38300a56b290b238](https://github.com/marcussacana/AquaPlusEditor/tree/ce068288217e287da62d7e6a38300a56b290b238)
- [Source 38: README.md](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/README.md)

