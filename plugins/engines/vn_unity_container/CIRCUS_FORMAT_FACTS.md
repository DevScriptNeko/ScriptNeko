# Circus Unity 5.5 asset formats

The Circus codecs target the exact Windows UnityFS6 player label 5.5.0f3, one plain CAB node, no opaque data hash, and independent LZ4HC blocks of at most 128 KiB. The CAB can exceed the SDK's public member limit. Only individual bounded serialized assets are exposed. Untouched compressed blocks keep their exact bytes. Changed blocks are verified by decoding before publication, and the output directory is reparsed.

The English native TextAsset body starts with CircusScr1.0, followed by little-endian pairs of command words and a UTF-8 literal table. String lengths use the canonical .NET 7-bit encoding. An exact literal command sequence identifies the dialogue and speaker operands. The writer appends a fresh UTF-8 literal and retargets only the selected call. It retains the original literals, the unrelated commands, the opaque footer and the authored names.

The graphic codec exposes inline RGB24 and RGBA32 Texture2D objects with an exact empty stream descriptor. It preserves metadata, dimensions, mip levels and unedited pixel bytes. The native archive writer copies all compressed blocks outside the changed payload ranges. Audio, video, dynamic calls, unknown players and alternate layouts are outside this codec.

## References

- [Unity Technologies content format notes](https://github.com/Unity-Technologies/UnityDataTools/blob/main/Documentation/unity-content-format.md)
- [.NET BinaryReader.Read7BitEncodedInt](https://learn.microsoft.com/en-us/dotnet/api/system.io.binaryreader.read7bitencodedint)
- [LZ4 block format](https://github.com/lz4/lz4/blob/dev/doc/lz4_Block_format.md)
- [Verified game's official Steam listing](https://store.steampowered.com/app/542290/)

The remaining layout facts were established locally on the pinned edition. The implementation ships no original game data, keys, game binaries or game-source code. Tests use synthetic fixtures and local verification receipts.
