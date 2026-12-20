# Gry3 source gates and historical Ren'Py compatibility

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. This separates format facts, provenance, local metadata qualification and proposed implementation. It provides no legal or runtime guarantee. See the [policy](LEGAL_AND_SOURCES.md) and [collection plan](GRY3_PLAN.md). Engine/tool licensing grants neither game-resource rights nor blanket authority over protection-related operations.

This source review ran no games, helpers, downloaded implementations or upstream serialization. It downloaded no assets, keys or game samples and changed no existing packages/manifests. Local observations came from separate bounded investigations; this document's original author read no Gry3 payloads. Folder IDs do not establish titles or stores.

## Exact historical Ren'Py sources

Static literal version reads, without import:

| Installation | Version | Author commit |
| --- | --- | --- |
| 698781 DDLC | 6.99.12.4.2187 | e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2 |
| 3068301/22296932 Katawa Shoujo | 6.16.5.525 | 4967862763b6e78e4fd76f529fa609a4bc8d7041 |

Tags and full commits were confirmed with read-only `git ls-remote`, without cloning examples. DDLC's loader, archiver and initialization files carry full MIT notices for Tom Rothamel, 2004–2017. Katawa's loader/init carry 2004–2013 MIT notices. Its archiver carries 2004–2012 notices and refers to `LICENSE.txt`, which is absent from the complete commit tree. The contemporary `license.rst` describes most engine code as MIT and identifies separate LGPL dependencies. Record that distinction rather than inventing a per-file MIT notice.

For comparison, Ren'Py 7.4.11.2266 at commit `ce49560cc60f4db7afbd57192e81c227cc669fe7` has 2004–2021 MIT notices in its loader, archiver and compatibility-pickle files, and selects `cPickle` under Python 2. This is a comparison, not the local version or blanket qualification of 7.x. The pinned links below retain every exact file.

Historical loaders call `pickle.loads` and archivers call `cPickle.dumps(HIGHEST_PROTOCOL)`. **Never execute these on game data**; our VM handles only bounded inert data.

### RPA3 representation and function

The ASCII header contains `RPA-3.0`, 16 hexadecimal index-offset digits, a separator, eight hexadecimal XOR digits and the writer's LF. The index is a standard zlib/pickle mapping from names to lists of offset/length tuples, with optional prefix bytes. XOR applies only to those numbers. The archiver writes raw single-segment payloads with an empty prefix. Inter-member gaps lie outside member spans; RPA imposes no payload compression.

The XOR value is public in the header; the historical writer uses a fixed value to reduce archive differences. No EXE, account or licensing secret is recovered. Official archiving documentation nevertheless describes deterring casual copying. Treat this as public metadata obfuscation with an acknowledged shielding function, not automatically as nonprotective or as a conclusion about statutory effectiveness. Custom handlers, extra keys and entitlement checks are excluded. Rights for the actual copy and publication remain separate.

### Separate protocol 2 writer

PSF CPython v2.7.18, commit `8d21aa21f2cbc6d50aab3f420bb23be1d081dac4`, defines the format in `pickle.py` and `pickletools.py`. `pickle.py` has no separate license header; the root includes PSF License 2 and historical BeOpen, CNRI and CWI terms. Use format definitions, not the implementation or runtime.

Python 2's `HIGHEST_PROTOCOL` is 2. `BINUNICODE` (`X`) represents UTF-8 text; `SHORT_BINSTRING` (`U`) represents bytes. `LONG1` and `TUPLE3` belong to protocol 2; `U` with length 0 is required for the empty byte prefix. `BINPUT`/`LONG_BINPUT` write explicit memo IDs; `BINGET`/`LONG_BINGET` read them. A dense zero-based memo was our parser limit, not a protocol requirement.

The admitted independent Python 2-only variant requires explicit protocol 2, a single segment/empty prefix, and a safe serializer for Unicode keys, bounded nonnegative integers, lists, tuples and the empty byte prefix. Exclude `C`, `B`, `FRAME`, `MEMOIZE`, constructors, imports and calls. A separate sparse-memo policy bounds both entry count and ID magnitude; it rejects overwrites, missing references, container aliases, cycles and foreign opcodes.

Preserve no-op verbatim. Changed output appends owned bytes and a safe index while retaining unselected payloads. Synthetic VM, grammar, bounds, snapshot and cancellation tests are required. This qualifies a format; it does not execute an old interpreter or provide complete pickle support. No `pickle.loads`, `Unpickler`, marshal or eval.

### Local container and images

Katawa metadata admitted 9/9 RPA archives with 1,955 members using protocol 2: 1,156 PNG, 490 JPEG, 163 RPYC and other types, not decoded at this stage. DDLC's first four refusals came from our dense-memo requirement, not proven protection or corruption. The separate Python 2 reader admitted 4/4 indexes, with 442 PNG and 13 JPEG candidates. Index totals are not decoded-pixel counts.

Loose RPY files belonged to the engine/common directory, not a qualified game scenario. Katawa has RPYC and no loose game RPY. The 8.0.3 source parser does not inherit 6.x compatibility.

A Ren'Py PNG/JPEG wrapper may delegate only to public `RasterImageCodec`, not upstream codecs, runtime or dependencies. W3C PNG facts and SDK source are pinned below; image rights remain separate. Test generated images, then every admitted local image with decode, exact empty/equal no-op, representable edits, reread and container checks. JPEG changes must be exactly representable under the SDK. Full fingerprints and unambiguous rules are mandatory: a suffix proves neither magic nor complete decoding.

This initial image scope excludes RPYC, marshal, AST, decompilation, compiled-file removal, loader edits, fonts/audio and RPY execution/compilation. Later RPYC qualification is separate.

## AQUAPLUS Steam SDAT

Folders `1149551/6086398` and `1151451/6150670` each had nine SDAT files, including eight short `Filename`-prefix matches. Missing EXEs prevent confident identification of title/edition from layout alone. Existing `sdat` / `steam-filename-pack-v1` may qualify the actual outer variant.

`ArcSDAT.cs` at `d2882f03` has scientificworld commit authorship and a morkt 2026 MIT file notice; retain both facts. The format facts are clear `Filename`/`Pack` sections, UTF-8 names, little-endian offsets/sizes and raw spans. No code was copied; bounded index-only checks are admitted. SDATA_DEC, EXE patches, TEX, scripts and Nintendo-console SDAT are excluded.

## Grisaia KIF

A separate inventory observed `Grisaia.exe`, Ares/cs2 PE version `2.6.1.67` and 22 non-font KIF/INT files. GARbro `ArcINT.cs` at `b09ee457`, with morkt 2014 MIT notices, distinguishes a clear fixed-name/little-endian offset-size directory from the first-member `__key__.dat` variant. The latter needs a main key, passphrase or scheme, transformed names/descriptors and Blowfish payloads. The EXE-passphrase helper was neither adopted nor executed. The marker is neither a secret nor proof of legal effectiveness.

Only 32-byte header checks confirmed the marker at offset 8 plus NUL in 22/22 files, without reading indexes, payloads, fonts or keys; source stats were unchanged. The local encrypted operation remains skipped by policy. An independent clear-only specification and generated tests may proceed for actual clear inputs. No local HG, SCN or text qualification, scheme recovery or key recovery is admitted.

## Saya NPK2

`JASTSongofSayaforSteam` PE version `1.0.0.0` and five NPK2 headers were observed. GARbro `ArcNPK.cs` at the same commit, with morkt 2016 MIT notices, has a clear IV, count and index size, but requires a separate scheme/options key before AES-CBC/PKCS7 index reads. Segments also use AES, with some DEFLATE. A public IV is not a key, and no raw complete-index path is established.

The header-only 5/5 proof read no index, payload, font or secret; stats were unchanged. Current scope covers external headers/bounds only, without `KnownKeys`, key acquisition, decryption or a profile. AES alone does not settle the whole legal assessment; function and basis remain unresolved. Independent raster wrappers and UI can proceed separately.

## Remaining queue

Siglus `SceneES/EN.pck` and Gameexe DAT need their own source, variant and function gates. A Siglus filename gives no compatibility with RealLive SEEN or LUCA SCRIPT. Archived legacy plugins are not sources for implementations, fixtures, tables, keys or aliases. A missing specification is a research gap, not automatic prohibition. Private evidence remains under `game-plugin-rewrite-gry3-20261022`.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2](https://github.com/renpy/renpy/tree/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2)
- [Source 2: 4967862763b6e78e4fd76f529fa609a4bc8d7041](https://github.com/renpy/renpy/tree/4967862763b6e78e4fd76f529fa609a4bc8d7041)
- [Source 3: loader.py](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/renpy/loader.py)
- [Source 4: archiver.rpy](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/launcher/game/archiver.rpy)
- [Source 5: __init__.py](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/renpy/__init__.py)
- [Source 6: loader.py](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/renpy/loader.py)
- [Source 7: __init__.py](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/renpy/__init__.py)
- [Source 8: archiver.rpy](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/launcher/game/archiver.rpy)
- [Source 9: license.rst](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/sphinx/source/license.rst)
- [Source 10: loader.py](https://github.com/renpy/renpy/blob/ce49560cc60f4db7afbd57192e81c227cc669fe7/renpy/loader.py)
- [Source 11: archiver.rpy](https://github.com/renpy/renpy/blob/ce49560cc60f4db7afbd57192e81c227cc669fe7/launcher/game/archiver.rpy)
- [Source 12: pickle.py](https://github.com/renpy/renpy/blob/ce49560cc60f4db7afbd57192e81c227cc669fe7/renpy/compat/pickle.py)
- [Source 13: build.html](https://www.renpy.org/doc/html/build.html#archives)
- [Source 14: pickle.py](https://github.com/python/cpython/blob/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4/Lib/pickle.py)
- [Source 15: pickletools.py](https://github.com/python/cpython/blob/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4/Lib/pickletools.py)
- [Source 16: LICENSE](https://github.com/python/cpython/blob/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4/LICENSE)
- [Source 17: REC-png-3-20250624](https://www.w3.org/TR/2025/REC-png-3-20250624/)
- [Source 18: ArcSDAT.cs](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/ArcFormats/Leaf/ArcSDAT.cs)
- [Source 19: LICENSE](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/LICENSE)
- [Source 20: ArcINT.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/CatSystem/ArcINT.cs)
- [Source 21: ArcNPK.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/NitroPlus/ArcNPK.cs)

