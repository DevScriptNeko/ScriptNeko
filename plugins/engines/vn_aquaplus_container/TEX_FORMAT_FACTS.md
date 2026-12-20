# Steam Texture RGBA: independent format and source facts

> Documentation review: 27 October 2026. This is a dated format-facts and
> qualification record. Earlier source pins, observations and test results
> retain their original dates and limits; this prose review neither repeats
> native-game checks nor grants rights over referenced code or assets.

Reviewed 2026-10-22. This is the distributable TEX-only factual subset of the
original `SIGLUS_AQUAPLUS_SOURCE_FACTS.md` review. The Python implementation
and synthetic fixtures are original; no foreign code, game image, table of
keys, executable or helper is incorporated. This document grants no rights
over game resources and makes no legal or runtime guarantee.

Primary author source: [marcussacana/AquaPlusEditor TEX.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/TEX.cs),
pin `ce068288217e287da62d7e6a38300a56b290b238` (2024-04-24).
The Steam path was introduced by
[`c469945ceca213f01497e65700f8fda0c5db51f1`](https://github.com/marcussacana/AquaPlusEditor/commit/c469945ceca213f01497e65700f8fda0c5db51f1)
on 2020-01-27 and subsequently changed by
[`bf42ebf6d73b4bc40219063f97f3e5043cd0c2bf`](https://github.com/marcussacana/AquaPlusEditor/commit/bf42ebf6d73b4bc40219063f97f3e5043cd0c2bf)
on 2020-01-30. No per-file license notice or repository LICENSE was established
for that pinned implementation. It supplies reviewed field/grammar facts,
not code or a dependency. Its SDAT decryption/EXE/font workflows are unrelated
and are not used.

The qualified container begins with the 12-byte `Texture` section identifier
padded with spaces. Fields are little endian: section end at 12, exact opaque
RGBA descriptor `0040000000001008` at 16, stored length at 24, width/height
u16 at 28/30. Pixel payload begins at 32. Stored length must equal section end
minus32. The accepted physical RGBA canvas is exactly four bytes per pixel;
other descriptors are refused rather than inferred from byte counts.

An `LZ77` payload has a16-byte header: expanded length, operation count and
token-data offset after its magic. Separate flag bytes precede token data,
MSB first: zero selects a literal byte; one selects a one-byte backward
distance and one-byte length-minus3. Overlap copies refer to already produced
bytes. The original author narrows the length sum to a byte; this independent
subset refuses length sums 256–258 that would wrap in byte arithmetic. Exact operation,
flag, input/output extents, bounds and cancellation are checked. There is no
identified embedded CRC, key, license call or protection layer in this path.
Compression and RGBA channel ordering are representation functions.

The base `steam-texture-rgba-lzss-v1` accepts unknown trailing sections for
read and byte-exact empty/equal no-op. A changed literal-only rebuild is
permitted only when the native file ends at zero alignment8. An author's
blind suffix copy is not proof that moving every suffix is safe. Another
historical author explicitly left Parts unresolved:
[Inori/SoftwareDevelopment png2tex](https://github.com/Inori/SoftwareDevelopment/blob/ee1a94d67abc78852cb470138d9e35d3c252b5ba/WhiteAlbum/png2tex/main.cpp).
No license was established there either; no code or suffix-deletion behavior
is adopted.

The distinct `steam-texture-rgba-fixed-tokens-v1` requires one exact88-byte
tail after zero alignment8: Parts length52/count1, eight f32 values
`0,0,width,height,0,0,1,1`, zero alignment; Anime length20/count0 and zeros.
Geometric field meanings are an inference, not a producer specification.
These identical tails accompany differing image hashes. The writer changes
only literal pixel values and preserves all compression tokens, positions,
lengths and other bytes. Before returning output, it checks every target
back-reference equality and reparses the complete result. This proves a
representable fixed-layout edit without interpreting or relocating the tail.
It does not prove arbitrary image editing or runtime acceptance.

The final RAM census of 192 PatternFade images and 5 loose TEX yielded195
full decodes/empty/equal exact no-ops and 193 fixed-token owned constant-image
changes with exact reread. Two foreign descriptors and two more complex-tail
changes remain refused. Profiles select only PatternFade90+102, bound to
complete source SHA and exact member/name/size/rule coverage. A small real
host proof used one image+89 passthrough members, checked the complete archive,
one change and a9,805-byte exact delta. Temporary outputs were removed.
Source SHA/stat and code SHA remained unchanged; no game runtime was run.

The 197 denominator excludes other graphics. Accepted Exi metadata exposes315
TEX names:10 font-named files were excluded;305 bounded prefixes suggest a
different compact16-byte/eight-bpp layout. Prefixes can include uninterpreted
body bytes; no pixel decoder or channel/palette/BCn mapping was established.
Other Exi names collide under the current SDAT policy. Nested Model PCK
metadata has only MDL/ANM records; embedded textures remain unqualified.
