# CBG1 images and exact-loader CBG2 promotion

This independently written subset uses the public ScriptNeko image/archive SDK.
No external implementation or original game resource is incorporated. New code
is GPL-3.0-only; the original ARC20 component retains its MIT notice.

## Primary facts reviewed before implementation

Pinned repository commit: `morkt/GARbro` at
`9d13e023a2116fb04f5295ddd9c8b0d5568508b5`.

- [ImageCBG.cs](https://github.com/morkt/GARbro/blob/9d13e023a2116fb04f5295ddd9c8b0d5568508b5/ArcFormats/Ethornell/ImageCBG.cs),
  SHA-256 `0759b7bc2b35b35de9de0c92c064c94127cceb55f308c674457e41664312bea3`:
  per-file MIT, morkt 2015–2018. Reviewed image field offsets, ordinary Huffman
  weight tree, alternating literal/zero runs, and left/upper byte prediction.
- [ArcBGI.cs](https://github.com/morkt/GARbro/blob/9d13e023a2116fb04f5295ddd9c8b0d5568508b5/ArcFormats/Ethornell/ArcBGI.cs),
  SHA-256 `574d48ef43779dad3170c3de936720cfda608f7b0c7b998b349045baea029f0b`:
  per-file MIT, morkt 2014–2015. Reviewed ARC20 structure and the deterministic
  header-seeded byte recurrence used for CBG compression metadata.
- [Repository licence](https://github.com/morkt/GARbro/blob/9d13e023a2116fb04f5295ddd9c8b0d5568508b5/LICENSE), MIT.

Private provenance copies, exact download receipts, local qualification and
independent review stay outside published source collection.

## Function and boundary

The CBG1 seed is an explicit unsigned field in the same image header. Its
deterministic byte representation applies only to the Huffman weight table;
the subsequent image bitstream is ordinary compression data. Sum/XOR fields
validate the represented weight table. This subset reads no external key,
credential, executable, licence database, activation state or access filter.
It implements that self-contained compression representation, not a general
decryption service. No BSE, DSC, CBG2, authentication or protection bypass is
included. A file requiring another layer is refused.

This function assessment is scoped to the reviewed plain CBG1 structure. It
does not establish rights to distribute game resources or translated assets,
or provide a blanket legal conclusion under Polish/EU law. The project-wide
legal/source review remains applicable.

## Explicit native variant

`vn_bgi:cbg1` version1.0.0 accepts only header version1, zero-terminated
`CompressedBG___` signature, and 8-bit grayscale, 24-bit BGR or 32-bit BGRA.
Other header bytes are preserved literally. Dimensions, table arithmetic,
Huffman depth, byte/operation counts, padding and RLE boundaries are checked.
Equal/empty exports return the original bytes. A changed image keeps geometry
and native colour representation, recomputes prediction and checksums, and
uses a complete uniform Huffman table with one literal RLE run. Compression
ratio can therefore be lower; no lossy pixel conversion is performed.

Prediction uses the existing public PNG decoder without adding dependencies.
The [W3C PNG filter specification](https://www.w3.org/TR/PNG-Filters.html)
defines bytewise Sub and Average reconstruction. Row0 maps to Sub. Subsequent
CBG rows map to Average after adding ceil(previous first-pixel byte/2) to each
first-pixel residual. Actual first-column values are computed independently by
vertical cumulative addition. Interior bytes and channel permutation are exact.
The temporary in-memory PNG has bounded dimensions, standard checksums and no
external input beyond the already bounded residuals; no file is written.

The Huffman reader lazily composes eight scalar tree steps into one byte
transition. Tables are local to a decode, bounded by 255 internal nodes and
256 byte values each; they contain only immutable node/symbol facts. The final
partial byte is replayed bitwise so exact symbol counts and zero padding remain
checked. This changes traversal cost, not the tree, symbol order or framing.

The explicit tall CBG1 configuration retains the same 16-million-pixel limit
and raises only the native height cap to 16,384. It exposes bounded horizontal
views and reconstructs edits by placing each view back in its original rows.
Unedited views retain their exact pixels. Equal/empty export still returns
the original native bytes; the original single-view configuration retains
its 8,192-pixel height cap.

The separate `vn_bgi:arc20-cbg1` archive variant exposes original native CBG1
bytes to this image codec, retaining ARC20's append-only writer and metadata
checks. Its selected original and replacement writer gates require exact CBG1.
For host passthrough verification, its reader can transport other members as
opaque stored bytes. This performs no CBG2/DSC/BSE decoding, interpretation or
key operation and grants no editable support for those resources. It is the
same unchanged-byte operation as copying the original archive. The original
`vn_bgi:arc20` raw variant keeps its strict CBG/DSC/BSE refusal.
All nonselected resources and old archive body bytes remain unchanged.

## Exact Making*Lovers CBG2 source variant

The separate `vn_bgi:cbg2-exact-promote-cbg1` codec accepts the explicitly
reviewed BGRA32, aligned, unit-quantization CBG2 source family. It is not a
generic CBG2 writer. Public format/math facts come from the pinned MIT
`ImageCBG.cs` above and
[the same revision's bit-stream contract](https://github.com/morkt/GARbro/blob/9d13e023a2116fb04f5295ddd9c8b0d5568508b5/ArcFormats/BitStream.cs).
The independently written decoder validates the132-byte represented metadata,
its checksums and internal pointer, bounded Huffman alphabets, row offsets,
coefficient counts, signed amplitudes and alpha history references. The AAN
inverse transform and RGB conversion use explicit float32 arithmetic. Row
iteration retains the public byte-availability boundary, including the final
row's alpha lookahead guard; coefficient bits cannot cross their native row.
Production uses the already supported NumPy game-assets extra, with no new
binary dependency. A private pinned-MIT comparison helper was used only for
qualification and is not shipped.

Empty/equal edits retain every original CBG2 byte. A changed image is encoded
losslessly as native CBG1, preserving dimensions, BGRA32 semantics and original
opaque header fields/seed. This intentionally changes its native representation;
it does not re-quantize DCT coefficients. Fresh CBG1 decoding must exactly match
every requested RGBA byte. Changed CBG2 coefficient streams are refused.

This route is bound to `vn_bgi:making-cbg-reviewed-loader-package`, an API2
physical package requiring both exact `Archive/data02400.arc` and
`Archive/data02401.arc` sources plus the exact reviewed `MakingLovers.exe`:
SHA-256 `1944dbe0f4e321fd39ecd6377f9b88eafb995dcbea93bfce27a037f73089d008`.
Read-only static inspection established a shared memory-buffer dispatcher:
the common magic and header version select CBG2; other matching CBG input
uses the existing CBG1 reader. The examined dispatch path has no filename,
per-member expected version or content-hash policy. The executable is neither
executed nor patched. Package closure and installation fingerprints prevent
silently applying this representation change to an unreviewed loader.

All physical files have separate immutable inputs/outputs. The executable is
copied byte-exact without becoming an editable member, and the installer builder
omits its unchanged content from patch payloads. Every archive member is exposed
for preservation, including any opaque member; only exact image rules admit
edits. The append-only ARC writer retains all original payload bytes. Selected
replacements must be exact old CBG2 bytes or validated lossless CBG1 with retained
geometry/opaque fields/seed. Older raw/CBG1 archive variants remain unchanged.

Bounds are128MiB native input, one4,194,304-pixel BGRA32 view,16/176-symbol
Huffman alphabets and depth32. Row prediction uses bounded vector arithmetic;
history references, integer/offset arithmetic, source/index snapshots, aliases,
callback changes and cooperative cancellation are checked. The image cache
retains at most two exact source-byte keys and64MiB of immutable pixel facts.
The three-file package requires SDK2.25.0. Another loader, quantization table,
geometry family or image role requires independent qualification. Native byte
round trips do not imply game-runtime, font, scene or redistribution acceptance.
