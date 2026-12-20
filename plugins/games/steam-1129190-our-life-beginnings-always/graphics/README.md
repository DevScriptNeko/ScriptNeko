# Our Life: Beginnings & Always — base English and graphics

This optional GPL-3.0-only package contains declarative profile metadata only. It has no Python entrypoint, original game data, image, script, font, executable or key and remains disabled by default. Minimum host SDK: **2.24.0**.

Target: the locally qualified **Windows Steam app 1129190** edition of [Our Life: Beginnings & Always](https://store.steampowered.com/app/1129190/). The Steam app identity labels the intended distribution; the exact source hashes below are the admission authority. A different build must be qualified separately. No VNDB identity is guessed.

## Enable and use

Enable/install the separate optional `vn_renpy_container` **1.28.0** or newer engine package, then enable this profile in the game-profile catalog. The host deliberately forbids executable dependency declarations in a data-only package; the recipe pins required codecs instead of activating them automatically. Select this exact profile and provide every listed native file, preserving its relative name.

The engine supplies `vn_renpy_container:rpa3-py2` **1.0.0**, explicit `rpa-3.0-python2-single-segment-v1`, `vn_renpy_container:raster` **1.0.0** with explicit `png`, `jpeg` or `webp`, and `vn_renpy_container:loose` **1.0.0** where a loose file is listed. No dialect auto-detection or fallback is used.

Import base English dialogues and graphics into the native workspace. The explicit source-locale restriction applies to dialogue and prevents importing this text as another language. Export to a new native output and preserve the original installation. No game runtime was executed during qualification.

## Verified scope

Version **1.2.0** imports **8,088 graphics**. The 53 additions are 52 archived
WebP images and one loose DIB32 icon. Each addition passed decode, equal-view
no-op and an actual pixel edit. The whole profile imported all graphics and
59 scripts. It projected 11,903 speaker associations across 39 native
identifiers. Joint export of a named dialogue and one WebP recovered both
edits and the same speaker on fresh read. All four originals and 10,732 other
archive members remained unchanged. No-op output was exact for all four files.

The previous version selected 8,035 images, including 7,582 PNG and 453 JPEG.

The isolated candidate also imported 59 base-English RPYC scripts with 33,431 editable fields; the other 45 scanned root scripts contain no projected units and are outside the selected rules. A complete host test passed exact no-op, simultaneous dialogue and PNG edits, preservation of 10,734 other members/files, original hashes and native ZIP bundler output. A second check used the installed codec and the same previously imported workspace. The bundler used a synthetic ready-operation boundary, not HTTP.

Every selected image was decoded by the current public SDK and passed byte-identical empty/equal-view no-op. Each selected archive passed full-source SHA-256 and native archive no-op hash checks. One actual PNG pixel/channel change per selected archive was encoded, reparsed, rebuilt to a hash sink and reread through the public archive codec. All original archive body bytes and unselected member extents were preserved. Transient pixels/new archive tails stayed in RAM; no game resources are distributed here.

PNG edits are lossless and fixed-geometry. JPEG supports only targets exactly representable by the native JPEG encoder; an arbitrary pixel change can be refused. Other language branches, unselected DLC, RPY source, other image families, generated text, fonts, audio/video, executable code and complete runtime/localization support are outside this profile. A recognized RPA header does not establish a compiled dialogue dialect.

## Exact sources

| Relative file | Bytes | SHA-256 |
| --- | ---: | --- |
| `game/archive.rpa` | 854088850 | `870aea0c667b43d659193c253044556545418857d72eaf0036e210490726905a` |
| `game/presplash_background.png` | 136461 | `cad72cc8f9e934212dcb207af38f924b15ac1e0e207870b2ef1b72b419b63db2` |
| `game/presplash_foreground.png` | 147758 | `d68b933ad2e8fae87e1e3e288516850e757210edf75c7e777fe72389db9718ed` |
| `game/icon.ico` | 4286 | `153f7201fbebf9c71d727e9492f8502f740bab3ee33896c6427f1b71865a1d19` |

Rules match explicitly selected RPYC scripts and admitted PNG/JPEG extensions in these fingerprinted files. Unsupported extension families remain passthrough. Rejected image candidates, if any, are explicitly excluded by filename.

## Evidence and rights

Private local proof: `1129190-GRAPHICS.json`. The current RPA/Python2 and raster format source/license gates are recorded in `plugins/engines/vn_renpy_container/README.md`. Only existing qualified codecs are used; no external implementation was added.

Dialogue/graphics candidate proof: `.artifacts/renpy-coverage-20261103/our-life-full-host-candidate-v1_1.json`. The official [Ren'Py 7.5.3 release](https://www.renpy.org/release/7.5.3) and [license](https://www.renpy.org/doc/html/license.html) are public; four local engine files matched the official 7.5.3.22090809 source commit exactly.

The copied root `LICENSE` applies to this new first-party profile metadata. It does not grant permission to redistribute the original game or modified game resources. Game-content rights, Steam/publisher terms and runtime/font acceptance remain separate.

## Native character display names

Version 1.3.0 requires RenPy provider 1.31. Its 73 display names
come from unambiguous native literal Character declarations in 1
members of the exact pinned script container. Native member SHA-256 provenance
is stored with each mapping. Dynamic names, conflicting declarations and
external identity mappings are not inferred. Unresolved roles retain aliases.
Speaker labels are UI metadata only; native RPYC exports keep original actor
identifiers. Game code and declaration expressions are never executed.


## Base English screens and default lookup values

Version **1.4.0** requires host SDK **2.25.1** and Ren'Py provider **1.58.0**. It adds 124 direct
screen and title fields in 13 modules and 192 editable default-language
lookup values in `tl/None/common.rpymc`. Native source lookup keys stay
intact. Existing dialogue keys and character metadata are preserved, and the
frozen 1.3.0 recipe remains available for historical workspaces.

The [exact Ren'Py 7.5.3.22090809 source](https://github.com/renpy/renpy/tree/23e313d5e0376c9a1b13ae6beb7861368f8acc5b)
documents explicit Python-version arguments on `PyExpr` and startup loading of
the default locale module. The installed archive also carries source siblings
that this Ren'Py loader skips inside RPA. They are left unchanged. Other
language branches, computed screen text, DLC that is not in this installation,
Mac icons, Windows executable icon resources, fonts and video are outside
this profile.

## Authored default UI fallbacks and literal actor

Version 1.5.0 requires Ren'Py provider 1.95.0. It adds 58 value fields to the ordinary editor from 56 distinct existing screen lookup identities and two literal branches returned by GetStepText. Native source callers and original lookup keys remain intact. Unedited fields add no native declaration. The default-language table shares the ordinary dialogue and graphics export. One literal native character definition supplies the display label for two source-attributed lines. Other expression results and player-dependent names remain dynamic. Older exact recipes remain available.
