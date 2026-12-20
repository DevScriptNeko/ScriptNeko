# Independent AQUAPLUS Steam SDAT container and qualified RGBA TEX

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Package **1.2.0**, public SDK 2.20, disabled by default. The original SDAT contract below
is unchanged. The separate `vn_aquaplus_container:tex` 1.0.0 image codec uses
only `{"variant":"steam-texture-rgba-lzss-v1"}` with the exact qualified RGBA
descriptor. It imports one PNG view while retaining every original byte.
Empty/equal exports are exact. A changed export currently requires a complete
qualified layout without an opaque tail; unknown metadata is never relocated.
The loose sample TEX files' 88-byte suffixes therefore permit import/no-op and
explicitly refuse changed export through this base variant.

The separate `{"variant":"steam-texture-rgba-fixed-tokens-v1"}` qualifies one
exact Parts/Anime suffix. It preserves every header, offset, flag, reference
token, padding byte and tail byte. Only literal pixel values can change, and
every retained LZSS reference must still reproduce the requested target.
Conflicting targets fail with `representability`; arbitrary image edits are
not promised. Other suffixes remain unqualified for this writer. No unknown
metadata is relocated or discarded. This is not full native image localization.

The independent bounded reader checks the 32-byte Texture header, section size,
dimensions, ordinary keyless LZSS flags, distances, lengths and exact stream
consumption. Other descriptors, 8-bit variants, nested model packages, scripts
and fonts are unqualified. Limits: native bytes 128 MiB, dimensions 8192,
16 million pixels, plus shared SDK PNG bounds. Own tests include raw RGBA,
mixed references, corruption, canonical snapshot checks and cancellation.
[Primary source and license findings](TEX_FORMAT_FACTS.md)
were recorded before implementation. No code or assets were adopted from the
unlicensed converter used for format facts.

`vn_aquaplus_container:sdat` transports opaque member bytes with public SDK
streams. Explicit configuration: `{"variant":"steam-filename-pack-v1"}`.
It implements only the readable `Filename    `/`Pack        ` outer structure,
not console SDAT/NPD, Nintendo sound archives, scripts, fonts or inner formats.

## Separate ordinal transport

`vn_aquaplus_container:sdat-ordinal` **1.0.0** requires
`{"variant":"steam-filename-pack-ordinal-v1"}`. It preserves duplicate,
case-colliding and NFC-colliding native names as separate physical records.
Each SDK name is `records/000000/<portable-native-name>` with a stable ordinal
key. The original name must pass portable path checks before prefixing;
unsafe native paths do not become acceptable through a virtual prefix.
Original name bytes and record order remain exact; no guessed game lookup
semantics or deduplication is introduced.

An empty/equal export preserves the archive. Changed members append and only
their ordinal's offset/length pair changes. Original bytes, padding, gaps and
suffixes remain in place. Every read/write uses an operation-owned absolute
position even if observers move a stream cursor. Fresh canonical metadata
and captured typed fields prevent caller snapshot/cache redirection. Host
source streams must remain immutable. Existing `sdat` 1.0.0 and its recipe
bindings remain unchanged; nothing is automatically migrated or retargeted.

This solves container identity, not inner-format support. It does not enable
unknown TEX descriptors, Exi/model formats or game dialogues. See
[ORDINAL_FORMAT_FACTS](ORDINAL_FORMAT_FACTS.md) for the independent contract.

`script_metadata.py` is an unregistered bounded diagnostic helper: at most
four signature bytes, no strings, dialogue units, transform or writer.
The 929 inspected resource BIN files have no qualified STSC/CSTS envelope;
unknown DBD-like metadata is not treated as editable text. See
[SCRIPT_METADATA_FACTS](SCRIPT_METADATA_FACTS.md). No dialogue capability is
declared by this package.

Local ordinal qualification on 2026-10-23 accepted metadata for all 18 SDAT
archives in two resource builds, totaling 55,996 records. The 17 archives
accepted by the original variant retain exact metadata/key/offset/size
parity. The formerly refused Exi source has 304 separate records and one
colliding-name group. Its full empty/equal no-op SHA and an owned 41-byte
changed append passed in RAM, preserving all other bytes. These are container
proofs; its inner textures and models remain unqualified. Source SHA/stat
stayed unchanged, with no writes to the game or saved asset files.

Before implementation, the source gate checked [ArcSDAT.cs](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/ArcFormats/Leaf/ArcSDAT.cs)
and its [adding commit](https://github.com/scientificworld/GARbro-Mod/commit/d2882f03b8ffa0094e5a289e2a3a27425dbac647).
Both the file and [root license](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/LICENSE)
state MIT. The commit author is scientificworld; the file header credits morkt
2026. Both attribution facts are recorded without resolving the discrepancy.
Only structural facts informed this fresh Python implementation; no external
implementation was copied or translated. No binary decoder, original asset,
key material, old ScriptNeko plugin or executable patch is included.

Format facts: section headers have a 12-byte label and little-endian uint32
length including the header. `Filename` contains relative uint32 offsets into
its body and NUL-terminated UTF-8 names; the first name offset determines the
table size. The next section starts at an 8-byte boundary. `Pack` contains a
uint32 count followed by uint32 absolute offset/size pairs. Payload remains raw
at this outer layer. A single leading backslash is a virtual root prefix;
the public member path drops it and converts separators, preserving disk bytes.

Only nonempty archives are supported. Inspection reads metadata only,
checks bounds/counts/UTF-8/portable names and
rejects aliasing, overlap, unknown labels and unsupported variants. Metadata is
limited to 32 MiB, members to 256 MiB and input/output to 16 GiB. New uint32
offsets must fit their fields. The host must provide immutable source snapshots:
metadata and size changes are detected, same-size payload changes are not.

A no-op is byte exact. A changed member is appended and only its offset/size
fields change; original order, labels, padding, name bytes and all original
payload bytes remain. This conservative append strategy can grow archives and
does not establish runtime acceptance. Synthetic fixtures are owned original
data. The local index/no-op findings are separate from inner-format support.
There is no complete game profile or certification of translation, image,
font or game runtime behavior. SDATA_DEC and executable modification are absent.

Local evidence (2026-10-22): eight of nine archives in installation
`1151441 / 6086446` pass the outer index checks. `Exi_UT2.sdat` is rejected for
duplicate or case-colliding normalized member paths; no ambiguity is resolved
by guessing. The smallest passing file, `SE_OnMemory.sdat` (622,112 bytes),
passed an in-memory no-op SHA-256 comparison; the original stayed unchanged
and no output game file was saved. At that container-only stage, inner
formats were not decoded.
