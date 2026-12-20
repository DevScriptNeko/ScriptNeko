# MAMIYA native contracts

The qualified edition is Steam Windows app **1394930**. It uses TyranoScript 5
inside Electron **7.1.2**, whose release pins Chromium **78.0.3904.113**.
Original ScriptNeko code is GPL-3.0-only. No game or third-party engine code is
included, translated into this implementation, evaluated or executed.

## Inputs and loader

The qualified package requires `resources/app.asar`, the original `MAMIYA.exe`
and `version`. The two runtime files have fixed SHA-256 gates and remain exact
read-only outputs. A missing or changed runtime is rejected. The archive uses
the existing ordinary packed ASAR variant; integrity metadata, unpacked files,
links and unknown header fields remain refused. No executable, signature,
fuse, integrity control or access check is changed.

Primary Chromium facts are pinned to
[`ec199aba849bfbf1e6169a881608b18e4bb6c74a`](https://chromium.googlesource.com/chromium/src/+/ec199aba849bfbf1e6169a881608b18e4bb6c74a/):

- `third_party/blink/renderer/platform/image-decoders/image_decoder.cc`
  selects JPEG and PNG decoders from input signatures, without a filename.
- `platform/graphics/deferred_image_decoder.cc` and
  `platform/graphics/image_frame_generator.cc` call that decoder factory.
- The upstream BSD license was reviewed; only format and call-contract facts
  are used. No Chromium implementation or binary is distributed here.

The local entry point uses an ordinary `file://` BrowserWindow. Image preload
uses DOM `img.src`; there is no custom protocol in that entry point. These
loader sources remain unmodified archive members.

## Lossless image changes

`chromium-jpeg-png-lossless` preserves untouched JPEG bytes. An edited JPEG
becomes lossless PNG **at its original archive path**, including `.jpg`.
The qualified loader detects its body signature. Follow-up imports accept both
native signatures; other formats are rejected.

The canvas, spatial views, fully opaque pixels and supported color metadata
remain fixed. APP/COM metadata is additionally preserved in an inert private PNG
chunk. Unsupported color modes, nontrivial EXIF orientation, malformed metadata
and unrepresentable alpha are rejected. This does not change generic JPEG
behavior or silently perform lossy recompression.

All **751 JPEGs** passed edited native export and fresh SDK pixel verification.
The profile also includes **1,807 static PNGs** and **21 APNGs** with **223 native
patch rectangles**. Both actual GIFs are editable through the distinct displayed-frame codec;
launcher ICO/ICNS files stay read-only. One file named `nextpage.gif` is natively
APNG and uses the APNG codec.

## English story and UI

Only explicit `sf.fbflang == 0` branches are selected. This is the independently
confirmed English branch. Source-language admission is fixed to `en`.

`ks-native-english-ui` selects **34,955 values in 145 files**:

- **34,766** complete story literals, including **22,410** native speaker links;
- **189** literal `text` fields of native `ptext`, `glink` and `dialog` tags.

The native parser drops unfinished bracket-token tails at physical line ends.
The additive line projection leaves those original bytes immutable and edits
only independently complete literals. It never closes or repairs a command.
The legacy strict parser is unchanged.

The observed native attribute parser removes quoted ASCII spaces and restores
`#` as `=`. Source captions use U+2005 spacing. The UI projection exposes ordinary
logical spaces and writes U+2005 for translated spaces. It uses native single or
double quote delimiters, without inventing backslash escapes. Argument tokens
require native ASCII-space separators. Expressions, macros, markup, ambiguous
quoting, duplicate fields and nonliteral values are not exposed.

Commands, labels, destinations, other attributes, other languages and all
script/HTML/macro/ignore bodies remain immutable. SDK export reconstructs bytes
from the original literal map and rejects ignored nontext changes, including
changed choice destinations. Explicitly approved story-text clearing retains
the native command stream.

All **373 `.ks` files** were inventoried: 360 scenario files and 13 read-only
plugin/macro files. The duplicate `else` in `002_chapter/02_df.ks` is not
ambiguous after checking the original handlers: first `else` sets the branch
boolean true; subsequent `else` skips to the same-depth `endif`. The narrowly
admitted duplicate has only whitespace before that immediate terminator. A
separate projection preserves the command verbatim and exposes four additional
English UI fields. A nonempty arm, `elsif` after `else`, unknown nesting or
unqualified marker shape remains rejected. No TJS or dynamic condition is
executed and the legacy strict parser remains unchanged.

## Native GIF displayed frames

`chromium-gif-png-lossless` exposes two native GIFs as seven full displayed views,
not their compressed native patch rectangles. An independently implemented
GIF89a record/LZW/interlace/composition reader agrees with Pillow for every
source view. Only fully transparent source RGB is normalized to zero; displayed
alpha is exact. The complete original GIF, including opaque XMP metadata, is
retained in an inert private PNG chunk.

An edited static GIF becomes PNG; an animation becomes full-canvas source-blended
APNG at the original `.gif` path. Every translated RGBA target, including partial
alpha, remains exact. All unselected displayed views, native frame delays and
infinite looping remain fixed. Display views are independent after promotion.
Follow-up imports validate the original envelope, dimensions, count, timing,
loop and blend/disposal contract before accepting the promoted body.

Bounds are 1 MiB original GIF, 8 MiB promoted body/aggregate replacement PNGs,
128 frames, 4096-pixel canvas sides and 8,388,608 aggregate displayed pixels.
Animated inputs require an infinite loop and delays of at least 20 ms. The final
native disposal canvas must be transparent, or the first displayed frame fully
opaque, so loop restart cannot inherit visible prior-cycle pixels. Finite loops,
unknown applications, plain-text/user-input controls, opaque background disposal,
malformed palettes/LZW, unsupported metadata and uncertain cycle state are
rejected. The two exact installed sources satisfy these limits.

Matching Chromium uses Skia commit
[`dba5c993df3fb95fed01f8131aa0401e83c9198f`](https://skia.googlesource.com/skia/+/dba5c993df3fb95fed01f8131aa0401e83c9198f/).
Its GIF reader handles loop applications and skips other application blocks,
including XMP. Original file headers were reviewed separately: Google/Apple BSD
headers and the GIF reader's MPL-1.1/GPL-2.0-or-later/LGPL-2.1-or-later alternatives.
Only native contract facts are used; no upstream code is copied or distributed.
The original [GIF89a specification](https://www.w3.org/Graphics/GIF/spec-gif89a.txt)
and PNG animation specification supply the wire-format facts.

## Ordered ASAR batch reads

Batch reads freeze primitive member selections after full index validation.
Fresh complete literal headers and source lengths are checked at every output
boundary; a final full public-index check catches caller mutations. Ordered,
non-nested callbacks never supply offsets. Alias, cancellation, reentrancy and
mutable-selection guards remain enforced. No source fingerprint or unrelated
member verification is skipped. The qualified SDK export produces byte-identical
native files with the batch path; it avoids rescanning all public member records
for every individual output.

## Verification limits

Native and SDK tests changed every selected English value, all JPEG images,
every newly included framework image and all original APNG patches. Fresh
imports checked text, native actors and exact pixels. Unselected archive members,
runtime files and installed sources remained SHA-256 exact. No game/runtime was
launched and no resource was uploaded. GPU rendering, fonts, gameplay and complete
localization acceptance are separate checks; static loader qualification does
not claim they were tested.
