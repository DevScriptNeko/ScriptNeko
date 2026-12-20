# No Sleep local MessagePack and actor adapters

This disabled-by-default staging plugin edits a narrow subset of local loose
MessagePack string maps. It accepts MessagePack-CSharp LZ4BlockArray wrappers
and plain maps, with bounded input, decoded size, row count and UTF-8 lengths.
Only non-empty plain values whose keys match `000_000` are exposed. Control
characters, markup-like syntax, URLs and all other keys remain unmodified. Key
shape does not establish dialogue semantics. Different language files are not
paired automatically.

No-op export reproduces the input bytes exactly. An edit writes a valid
literal-only LZ4 block and verifies the entire decoded map. The rebuilt data
may be larger. This is an independent implementation based on these public
format descriptions; no game code or content is bundled:

- [MessagePack specification](https://github.com/msgpack/msgpack/blob/master/spec.md)
- [LZ4 block format](https://github.com/lz4/lz4/blob/dev/doc/lz4_Block_format.md)
- [MessagePack-CSharp serializer and wrapper format](https://github.com/MessagePack-CSharp/MessagePack-CSharp/blob/master/src/MessagePack/MessagePackSerializer.cs)

On private input copies, a separate LZ4 implementation accepted rebuilt data.
This does not verify the game's loader, output in game, platform compatibility,
language pairing, complete coverage or other metadata and integrity checks.
Use only with the matching separately verified experimental profiles. No DRM
or encryption handling is implemented. The `folder.bytes` catalogue observed in
this installation contains paths, not observed integrity fields, but this does
not rule out other integrity mechanisms.

Cancellation is checked around parse and render but not within each bounded
LZ4 block. The implementation is an experimental prototype and requires
independent security and integration review before distribution or activation.
Legal assessment depends on rights and jurisdiction; no legal guarantee is
made. All processing is local.


The opt-in `nosleep-msgpack-lz4-string-map-lines-v1` variant also admits LF only. CR, other control characters and suspected markup are refused; every edited value must preserve its original ordered sequence of line breaks, with at most 64 breaks per value. The existing `nosleep-msgpack-lz4-string-map-v1` variant retains its single-line policy. No game loader or rendered result has been verified.

## Native No Sleep character links

The v47 PsyncA compiled script and plain IL2CPP v31 actor data are read locally.
Direct native Talk calls bind an explicit character enumeration value and
localized scene key. An exact original enumeration record provides the
display label. Dynamic and ambiguous bindings are unassigned. The actor and
script files are immutable auxiliary inputs. They are not redistributed.

Technical references include the published [MessagePack wire format](https://github.com/msgpack/msgpack/blob/master/spec.md)
and the pinned MIT [IL2CPP metadata structure description](https://github.com/Perfare/Il2CppDumper/blob/4741d46ba9cd6159c5d853eb9d6fc48b4bfa2b1a/Il2CppDumper/Il2Cpp/MetadataClass.cs).
The bounded implementation contains no upstream source or game assets.

The separate `profile_nosleep_native_assets` profiles combine these native
actor inputs with the four authored text locales and 3,324 qualified textures.
The English real-file host imports the full gallery and all 127 selected text
documents. Its 555-file no-op export is byte-identical; edited text, native
actor labels and BC1/BC3/BC7/raw image changes survive fresh native reimport.
See that profile's README for the supported scope. These integration checks
do not establish rendered game output or font coverage.


## Bounded native projection cache

Somnium2 keeps at most one 32 MiB operation-independent projection entry in memory.
The entry contains only immutable primitive names, hashes and payload bytes.
Every invocation still validates its exact configuration and language context,
rereads every physical input and computes every complete source SHA-256 before
cache lookup. Returned indices, members and bindings are always newly created;
caller mutation cannot poison the stored projections. Oversized entries use the
original parsing path. There is no disk cache or skipped native format guard.
