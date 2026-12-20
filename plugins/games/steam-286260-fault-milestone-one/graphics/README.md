# Japanese base dialogue and graphics — partial qualification

Version **1.3.0** selects the remaining JPEG container whose original name
ends with `.png`. Its dimensions and JPEG encoding are retained. The
combined Windows test imported 949 graphics and
6,628 editable Japanese-base dialogue fields. It
projected 5,416 speaker assignments across
56 native identifiers. A named
dialogue edit and an exactly representable JPEG edit were recovered by a
fresh read. All four originals, the other archive members, and no-op
output remained byte-identical. The profile uses SDK 2.24.0 and the
`vn_renpy_container` provider 1.29.0 or newer.


Version 1.2.0 requires SDK 2.24.0 and declares Japanese as the source locale for 18 selected predominantly Japanese base scripts (6,628 editable fields), together with 948 PNG/JPEG images. A local native host verified exact no-op, simultaneous script and PNG changes, original archive integrity and the ZIP bundler on this exact fingerprinted edition. The ZIP test used a synthetic ready-operation boundary and did not test HTTP or authorization. The local engine identifies the 6.99.13 family but not an exact build. Other language branches, fonts and runtime remain excluded. The following section describes the earlier graphics-only version, not the current scope or SDK requirement.

## Previous graphics-only qualification

# fault - milestone one — verified PNG/JPEG graphics

This optional GPL-3.0-only package contains declarative profile metadata only. It has no Python entrypoint, original game data, image, script, font, executable or key and remains disabled by default. Minimum host SDK: **2.20.0**.

Target: the locally qualified **Windows Steam app 286260** edition of [fault - milestone one](https://store.steampowered.com/app/286260/). The Steam app identity labels the intended distribution; the exact source hashes below are the admission authority. A different build must be qualified separately. No VNDB identity is guessed.

## Enable and use

Enable/install the separate optional `vn_renpy_container` **1.4.0** engine package, then enable this profile in the game-profile catalog. The host deliberately forbids executable dependency declarations in a data-only package; the recipe pins required codecs instead of activating them automatically. Select this exact profile and provide every listed native file, preserving its relative name.

The engine supplies `vn_renpy_container:rpa3-py2` **1.0.0**, explicit `rpa-3.0-python2-single-segment-v1`, `vn_renpy_container:raster` **1.0.0** with explicit `png` / `jpeg`, and `vn_renpy_container:loose` **1.0.0** where a loose file is listed. No dialect auto-detection or fallback is used.

Import graphics into the native workspace. Edit only the selected PNG frame/canvas dimensions and export to a new native output. Keep your original installation unchanged and review the exported delta before using it. No game runtime was executed during qualification.

## Verified scope

948 admitted images: **817 PNG** and **131 JPEG**; 948 packed and 0 loose.

Every selected image was decoded by the current public SDK and passed byte-identical empty/equal-view no-op. Each selected archive passed full-source SHA-256 and native archive no-op hash checks. One actual PNG pixel/channel change per selected archive was encoded, reparsed, rebuilt to a hash sink and reread through the public archive codec. All original archive body bytes and unselected member extents were preserved. Transient pixels/new archive tails stayed in RAM; no game resources are distributed here.

PNG edits are lossless and fixed-geometry. JPEG supports only targets exactly representable by the native JPEG encoder; an arbitrary pixel change can be refused. RPYC/RPY scenario text, WebP/other image families, generated text, fonts, audio/video, executable code and complete runtime/localization support are excluded. A recognized RPA header does not establish a compiled dialogue dialect.

## Exact sources

| Relative file | Bytes | SHA-256 |
| --- | ---: | --- |
| `game/9i.rpa` | 137609340 | `34cf8d06f3e1c67d186b2e19d58990291fd92b6eb273042f51e1ec99754a8070` |
| `game/aero.rpa` | 73732068 | `8fb5dfa1cd7dc163326eaf7aa48a4f31ffee7f645dc06b49b98b8571350262d2` |
| `game/archive.rpa` | 552902115 | `e7ba8b055cb125fea71eab9472e9870fcc8eb00e8e09d19faeb172b8d3cbfa88` |
| `game/archive2.rpa` | 62902224 | `85e86be635b0516a91a351d01be910fc395a35627b5d556a7fd3863df315f92f` |

Rules match only admitted PNG/JPEG extensions in these fingerprinted files. Unsupported extension families remain passthrough. Rejected image candidates, if any, are explicitly excluded by filename.

## Evidence and rights

Private local proof: `286260-GRAPHICS.json`. The current RPA/Python2 and raster format source/license gates are recorded in `plugins/engines/vn_renpy_container/README.md`. Only existing qualified codecs are used; no external implementation was added.

The copied root `LICENSE` applies to this new first-party profile metadata. It does not grant permission to redistribute the original game or modified game resources. Game-content rights, Steam/publisher terms and runtime/font acceptance remain separate.

## Complete selected native-host verification

Version 1.3.0 was verified across every asset selected by this exact
recipe: 18 native dialogue documents,
6,628 editable fields, 5,416 native actor links,
and 949 images (979 decoded views).
Every one of the 4 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (18 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native actor links retain source aliases. They do not establish a display-name
or VNDB identity mapping.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.

Version 1.4 adds local authored character names to 5,050 dialogue fields. It retains all 949 images and 6,628 Japanese fields of the verified profile. Narration and control aliases are preserved. Runtime and excluded compiled scripts remain unverified.

Version 1.5 adds 55 verified direct screen literals. Shared UI lookup keys and pre-existing dialogue keys remain unchanged.

## Exact English source variant

Version 1.6.0 includes a separate English recipe using the installed English chapters and lookup values. Select the English or Japanese profile explicitly in the chooser. The existing Japanese exact identities and recipes remain available. The English variant imports 7,040 editable fields in 26 compiled modules and 949 graphics. Native speaker aliases are preserved. The 54 literal English display names come from matching the base Character declaration lookup operand against the installed English actor translation table. The explicitly unnamed narrator and pcenter keep native aliases. Four authored percentage-sign statements and a control-only interface declaration remain untouched. The English recipe requires the original 'game/aero2.rpa' alongside the four already known sources. No loaded file is executed during format handling.
