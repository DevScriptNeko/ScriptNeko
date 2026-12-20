# Qualified Tyrano/Electron containers and literal text

Original code: GPL-3.0-only, as provided in LICENSE. This disabled-by-default
API2 package requires SDK2.20.0 and the host's game-assets/Pillow environment.
It imports public SDK contracts only. Edition profiles are separate inert data.

## Exact scope

- `vn_tyrano_electron:asar` version1.0.0: configuration
  `{"variant":"asar-packed-electron7-no-integrity-v1"}`.
- `vn_tyrano_electron:ks` version1.0.0: configuration
  `{"variant":"tyrano5-ks-utf8-literals-v1","language":"fbflang-0-explicit"}`
  selects direct literals in the qualified English conditional branches.
  `language:"unfiltered"` is a separate explicit author/test projection and is
  not the MAMIYA profile's language selection.
- `vn_tyrano_electron:png` and `:jpeg` version1.0.0 delegate to the host's public
  `RasterImageCodec` with exactly `{"format":"png"}` or `{"format":"jpeg"}`.
  Geometry and frame identities remain fixed. Unchanged/equal images are exact;
  JPEG edits may be refused when their decoded pixels are not representable.
- `vn_tyrano_electron:apng` version1.0.0 uses configuration
  `{"variant":"apng8-rgba-native-rectangles-v1"}`. This independently written
  PNG3 adapter exposes original native RGBA8 animation **patch rectangles**,
  including an independent default poster when present. These are not flattened
  composited frames. Canvas size, patch positions, timing numerator/denominator,
  loop count, disposal and blend controls remain unchanged. Editing a patch can
  naturally affect its later composition according to those retained controls.
  Changed patches are losslessly compressed; unselected compressed streams and
  safe opaque ancillary chunks remain exact. Chunk CRCs and animation sequence
  counters are validated and rebuilt. Equal edits return the original bytes.

This is a subset of plain Tyrano5 source and ordinary packed ASAR. It does not
execute JavaScript, Electron, game scripts or an engine. Tags, attributes,
variables, labels, speaker directives, script/HTML/macro/ignore bodies and
unselected language branches remain opaque. No settings, save files, audio,
fonts, engine implementation or game assets are supplied.

## Source and integrity gate

The format facts were reviewed before original implementation:

- [W3C PNG3 Recommendation, 24 June 2025](https://www.w3.org/TR/2025/REC-png-3-20250624/),
  section11.3.6: public APNG chunk layouts and animation controls. The adapter is
  original code; no upstream implementation or new dependency is included.
  Only bounded noninterlaced RGBA8 sources are admitted. Bounds are32MiB native
  bytes,128 patches,128million aggregate patch pixels and100000 chunks. Unknown
  critical or unsafe-to-copy ancillary chunks are refused. Pixel decoding and
  PNG encoding use the existing public SDK helpers. Other APNG color/interlace
  variants need separate qualification.

- [Official ASAR format](https://github.com/electron/asar/blob/fde819a77fea5f6ca4f5f774cc78e033c04efc9f/README.md):
  Pickle-framed JSON directory, relative decimal offsets and uncompressed file
  concatenation. [Its exact MIT license](https://github.com/electron/asar/blob/fde819a77fea5f6ca4f5f774cc78e033c04efc9f/LICENSE.md)
  was reviewed; no upstream implementation is copied or translated.
- [Electron ASAR integrity](https://github.com/electron/electron/blob/7d62a5483dafa6302f5c3b980ac5f4eaca7eef42/docs/tutorial/asar-integrity.md)
  and [fuses](https://github.com/electron/electron/blob/7d62a5483dafa6302f5c3b980ac5f4eaca7eef42/docs/tutorial/fuses.md):
  Windows embedded ASAR integrity requires Electron30 or later. The qualified
  local MAMIYA runtime declares Electron7.1.2, predating that facility.
  Static PE resource-directory inspection found no external named
  `Integrity/ElectronAsar` resource; all packed archive entries lack integrity
  fields. No executable, fuse, signature, entitlement or access check is altered.
- [Official Tyrano syntax reference](https://tyrano.jp/tag/) and token boundary
  facts at [v514 commit e46b9f5](https://github.com/ShikemokuMK/tyranoscript/tree/e46b9f516d99f77e7de2a4c5f4c553397359f4ea).
  The exact `LICENCE.txt` and `readme.txt` terms were reviewed. They restrict
  redistributing TyranoScript itself; this package includes none of its engine
  or parser source. The parser here is independently written from public syntax
  facts and is licensed as original ScriptNeko work.

Ordinary ASAR framing is packaging, not a secret-key transform. Integrity
metadata, links, unpacked files, unknown properties, transforms, aliases,
overlaps and unqualified runtime variants are refused. Do not configure a
different installation merely because it has an `app.asar` filename.
An exact profile/source fingerprint and the runtime gate are required for the
qualified edition. Format compatibility grants no rights to game content.

## Container safety and writing

The parser uses strict finite UTF-8 JSON with duplicate-key rejection and
portable, case/normalization-unique paths. Limits are32MiB metadata,16GiB archive,
256MiB/member,100000members and64directory levels. Reads/writes are at most64KiB.
Only fresh complete literal header bytes plus source length can reuse bounded
immutable parsed facts. Exactly two fact sets may be retained for alternating
original/output verification, with an aggregate128MiB budget including complete
literal header keys and retained primitive tuple/string/integer heap sizes.
The prior entry is evicted when the pair would exceed that budget. A path, mtime
or digest alone never authorizes reuse.
Cache lookup/swap/commit and the aggregate budget are atomic; each operation pins
its matching immutable facts locally. No cache lock surrounds source I/O or
caller callbacks, and concurrent codec users cannot redirect each other's facts.
Every public and opaque snapshot/member field is checked against those facts.
Returned records are fresh and cannot mutate the cached primitive tuples.

An empty/equal rebuild returns the source bytes exactly. Changed replacements
are frozen privately and checked by repeated digests. The writer retains the
entire old opaque payload, appends changed bytes and changes only selected
offsets/lengths in the JSON tree. A complete seekable virtual output plan is
reparsed before the first caller write; copied ranges use that same plan.
Unselected file contents, including opaque gaps/trailers, remain byte-identical.
Failed/stale/cancelled writes belong in the host's unpublished staging area.

There is no payload checksum in this admitted ASAR variant. The host must
provide immutable source streams; metadata checks cannot detect every same-size
mutation of an unselected opaque body. Exact-edition profiles additionally pin
the complete source archive SHA-256.

## Literal safety and language scope

Only direct UTF-8 literal spans are editable. Commands and bracket tokens are
preserved byte-for-byte; no tag parameter, interpolation, HTML or script body is
translated. Replacements cannot introduce brackets, markup, controls, newlines,
command prefixes or edge spacing. Empty, shorter, longer and Unicode literals
are supported. The original snapshot and the changed projection are reparsed.

For MAMIYA, the plain initialization script maps JP to language1, CN to2,
TW/MO/HK to3 and an explicitly labeled English fallback to0. The profile pins
only resolved `sf.fbflang == 0` conditional scope. Other branches and
unconditional strings remain verbatim; complex language expressions remain
opaque. Source locale is a selected contract, not inferred from an ordinal.
Chapter/bonus scope and excluded files are specified by the edition profile.

Own generated fixtures are in `tests/test_rewrite_tyrano_asar.py` and
`tests/test_rewrite_tyrano_ks.py`. Native game-runtime behavior, fonts, branching,
all dynamic/interface text and redistribution permissions remain separate
acceptance questions. No original resource or executable fixture is distributed.

## Qualified MAMIYA native additions

The optional exact-runtime ASAR package, Chromium lossless JPEG/PNG promotion
and English story/UI projections are documented in
[MAMIYA native contracts](MAMIYA_NATIVE_FACTS.md). Their explicit variants do not
change the generic raster codecs or legacy strict Tyrano parser.
