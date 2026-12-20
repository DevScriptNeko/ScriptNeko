# Gry5 — investigation results

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Date: 2026-10-23. All 16 supplied depot/build directories investigated according
to [the plan](GRY5_PLAN.md). This stage adds measured evidence and a queue; it
does **not** implement or activate new game profiles or claim complete dialogue
and graphics support. Original games were opened read-only, never executed.

**Maintainer decision, 2026-10-23:** the supplied files are final; skip the
incomplete sets. `648581/3172023` (428) and `888791/3337603` (Sabbat) are
excluded from further work on these inputs. The other 14 editions remain in
the queue, subject to their separately recorded format/source gates.

## Edition matrix

The numeric input directories are depot/build labels, not automatically verified
application IDs. Titles are corroborated by local metadata and publisher sources.
The If My Heart Had Wings match is strong but lacks a local application manifest.

| Input depot/build | Game | Evidenced engine / container | Result and remaining scope |
| --- | --- | --- | --- |
| `1144301/16786924` | [ef — the first tale, English All Ages](https://store.steampowered.com/app/1144300/) | minori / PAZ, EXE 1.1.0.0 | Eight PAZ headers inventoried. No admitted new PAZ parser or transformation. |
| `1145031/4166145` | [ef — the latter tale, English All Ages](https://store.steampowered.com/app/1145030/) | minori / PAZ, EXE 1.1.0.0 | Eight PAZ plus split `bg.pazA/B`. Separate multi-file and variant/source review needed. |
| `1277941/6903191` | [Kinkoi: Golden Loveriche](https://store.steampowered.com/app/1277940/) | Unity 2020.3.8f1, Mono | All five standard UnityFS containers passed index/no-op checks. Nine DAT files totaling 1.977 GB remain opaque; no dialogue/Texture2D interpretation. |
| `1608291/20264817` | [GNOSIA](https://store.steampowered.com/app/1608290/) | Unity 2019.4.17f1, Mono | 19/20 UnityFS containers passed. `catalog.bundle` uses ordinary LZMA storage, currently unimplemented; this is a compression gap, not evidence of encryption. |
| `1609232/25889443` | Scarlet Hollow | Ren'Py 8.0.3.22090809 / RPA-3.0 | 8,567 records accepted, including 199 RPY, 208 RPYC and 7,489 PNG/JPEG entries. Source/raster samples passed; current RPYC variants target 6.x, not this 8.x edition. |
| `2106841/20284335` | [PARANORMASIGHT: The Seven Mysteries of Honjo](https://www.square-enix-games.com/en_US/home/uncover-dark-truth-paranormasight-seven-mysteries-honjo) | Unity 2021.3.8, IL2CPP | Six localization UnityFS containers passed index/read/no-op. Main 35 files have an unresolved nonzero outer representation. Serialized objects/textures not interpreted. |
| `2593371/19695107` | The Hungry Lamb | Unity 2021.3.18f1c1, IL2CPP | Five loose SerializedFile22 headers checked with correct extended lengths. No existing independent object/text/texture parser or writer. |
| `315811/11287862` | eden*, English | minori / PAZ, EXE 1.0.0 | Eight PAZ prefixes inventoried; no keys, transform or payload decoding. |
| `326481/3759804` | [If My Heart Had Wings](https://moenovel.com/imh/) | ADV Player HD / WillPlus, EXE 1.0.5.5 | 15 ARC archives inventoried. No active new independent AdvHD codec; archived legacy implementation remains inactive. |
| `421661/7930398` | [Harmonia](https://store.steampowered.com/app/421660/) | Siglus, EXE 1.1.108.0 | All 35 opaque Scene records read and exact archive no-op passed. All 2,341 G00 headers inventoried; 302 pixel decode/no-op samples passed. Scene plaintext remains outside admitted scope. |
| `438131/1035581` | [Root Double — Xtend Edition](https://sekaiproject.com/products/root-double-before-crime-after-days-xtend-edition/) | CPK / @UTF; exact engine unconfirmed | Six CPK headers, two XTX font headers and opaque `sn.bin`. Container names do not identify an engine. No CPK/XTX/sn.bin implementation or font decoding. |
| `629651/16701741` | [Symphonic Rain](https://www.kogado.com/sw/contents/kuroneko/sr2017/ja/) | KOGADO HyPack family | 220 PAK headers: 219 `00 03`, one `01 03`. Data depot has no EXE. No new HyPack/script parser; absence of an EXE alone does not prove a broken depot. |
| `648581/3172023` | [428: Shibuya Scramble](https://www.spike-chunsoft.com/games/428-shibuya-scramble/) | AGAR 1.2; exact runtime engine not asserted | **Skipped by maintainer: incomplete supplied set.** Nine files / 20.4 MB, including 11 MB `core_patch.wad`. Existing AGAR1.1 reader refuses 1.2. Header findings retained; no further work on this input. |
| `745961/6187244` | [A Sky Full of Stars](https://store.steampowered.com/app/745960/) | ADVPlayerHD / WillPlus | 17 ARC archives; no active new independent archive/script codec. Same family as IMHHW does not establish identical variants. |
| `857451/3508164` | [ISLAND](https://store.steampowered.com/app/857450/) | CatSystem2 / KIF | 28 INT headers; 27 have the key-variant marker. `movie.int` lacks it and declares eight records, without further qualification. No key recovery, archive transform, CST/HG3 decode or game writes. |
| `888791/3337603` | [Sabbat of the Witch](https://store.steampowered.com/app/888790/) | KiriKiri-family XP3 | **Skipped by maintainer: incomplete supplied set.** Six of ten XP3 files have zero prefixes; four have unsupported info/name-extension layout. All ten metadata probes refuse safely. No further work on this input or signature changes. |

## Measured proofs

- **UnityFS:** 30 admitted containers passed complete byte-identical no-op to
  SHA-256/length sinks: Kinkoi five, GNOSIA 19, PARANORMASIGHT six. Sampled opaque
  node reads do not interpret dialogue or textures. GNOSIA's one LZMA-storage
  refusal remains separate from those successful cases.
- **Scarlet Hollow:** only 140,199 metadata bytes read for the 5,636,446,156-byte
  RPA, with bounded inert directory parsing; no Python pickle was executed.
  Twelve source samples totaling 1,563,479 B passed parse and empty/equal no-op,
  exposing 640 units in 11 files with an explicitly empty character allowlist.
  A separate longer/empty source edit passed in RAM. Four raster entries,
  representing only two unique payloads, passed decode/exact no-op. These are
  samples, not all 199 sources or all 7,489 image entries.
- **Harmonia:** full Scene no-op is 2,184,130 B. All 35 stored records were read
  only as opaque data; secondary flag 1 was preserved. Header census: 2,341 G00
  totaling 2,857,813,898 B, with 158 type0 and 2,183 type2. Actual pixel/no-op
  sample: 302/302 passed (68 type0, 23 strict single-region, 57 separate-region,
  153 linked-region, one sparse-region). **2,039 images remain untested by the
  full decoder**. No codec was changed to make samples pass.
- **Existing synthetic regressions:** 15 UnityFS plus 16 Ren'Py-container tests
  passed. These are owned fixtures; no original game asset was added to tests.
- **Read-only boundary:** each group's local receipts check source size/mtime
  invariance. Outputs are counts, metadata and digests, not extracted resources.
  No game was launched, patched or represented as runtime-qualified.

## Input completeness

The maintainer confirmed that copying/downloading is finished and instructed
skipping incomplete inputs. Sabbat's six zero prefixes and 428's
patch-only-looking subset therefore close these two inputs as **skipped**, not
as supported or pending confirmation. Files remain untouched and are not
deleted. A future complete edition needs fresh qualification; the decision
does not label every edition of either game corrupt or justify guessing bytes.

Conversely, the zero legacy 32-bit length fields in checked Unity SerializedFile22
headers are normal for their extended 64-bit representation. All ten checked
headers across PARANORMASIGHT/Hungry Lamb are nonzero beyond those fields and
their extended file sizes equal physical lengths. The 35 unknown PARANORMASIGHT
prefixes also contain nonzero data. Do not misclassify these as empty downloads
or infer encryption just because UnityFS magic is absent.

## Recommended implementation queue

1. **Shared Unity work:** bounded LZMA storage, then independently specified
   SerializedFile/object metadata, localization/TextAsset and texture/external
   stream handling. These serve four games, but each schema stays an explicit
   variant. Do not restore UnityPy/FMOD dependencies discarded by the audit.
2. **Harmonia and Scarlet Hollow graphics:** finish selected-raster qualification,
   then explicit graphics-only profiles and host import/edit/export/patch tests.
   Do not claim dialogue support from those profiles.
3. **AdvHD/WillPlus:** independently qualify the common ARC directory before
   separate image and WS2/WSC variants for IMHHW and A Sky Full of Stars.
   Use new owned fixtures rather than reactivating archived code.
4. **Clear new container variants:** CPK/@UTF for Root Double and HyPack for
   Symphonic Rain. Record exact grammars and
   prove raw transport/no-op before text or image writers.
5. **Unresolved layers:** minori PAZ, Kinkoi DAT, PARANORMASIGHT outer files,
   Siglus scenes, keyed KIF and compiled Ren'Py8 each
   retain their own format/function/source gate. Continue independent safe
   parts; do not guess keys, bytecode references or writer semantics.

Prioritize verified work, not an artificial blanket engine count. A source or
container profile is not an automatically installable translation: executed
script precedence, branching, fonts, native rendering and game-runtime checks
remain separate. Optional VNDB IDs were not guessed; add them to later profiles
after direct title verification.

## Sources and reproduction

[Existing source/legal rules](LEGAL_AND_SOURCES.md),
[engine gates](ENGINE_SOURCE_GATES.md),
[KIF facts](GRY3_SOURCE_GATES.md#grisaia-kif),
[Ren'Py source workflow](RPY_SOURCE_EDITING_FACTS.md),
[Unity codec](../../../plugins/engines/vn_unity_container/README.md),
[Ren'Py codec](../../../plugins/engines/vn_renpy_container/README.md),
[Siglus opaque contract](../../../plugins/engines/vn_siglus_container/SCENE_OPAQUE_FORMAT_FACTS.md),
[KiriKiri codec](../../../plugins/engines/vn_kirikiri/README.md),
[AGAR codec](../../../plugins/engines/vn_agar/README.md).

Additional primary references: [Ren'Py 8.0.3 release](https://www.renpy.org/release/8.0.3),
[Unity compression](https://docs.unity3d.com/2019.4/Documentation/Manual/AssetBundles-Cache.html),
[XP3 engine source](https://github.com/krkrz/krkrz/blob/master/base/XP3Archive.cpp).
Existing reviewed codecs were reused; no foreign implementation, key table or
game resource was incorporated. Before any new implementation, pin its exact
source/license evidence and distinguish independent facts from adapted code.
No formal clean-room or universal legal clearance is asserted.

Private reproducible scripts and receipts are under
`.artifacts/gry5-research-20261023/group-a/` through `group-d/`, including native
counts/hashes, source stat checks, synthetic test logs and exact capped sample
coverage. They are excluded from releases. This stage changed documentation
only; the plugin registry, manifests, engine source and user data are unchanged.
