# No Sleep native catalogue integrity

These facts qualify one exact local Windows snapshot associated with Steam
2752180. They do not certify game runtime or another edition.

## Sources and implementation boundary

- Official [Unity Addressables 2.3.1 package](https://download.packages.unity.com/com.unity.addressables/-/com.unity.addressables-2.3.1.tgz),
  SHA-1 `5d870284b3d9ea49a95c391511d346cef111ef0e`.
- Its declared [Scriptable Build Pipeline 2.1.5 dependency](https://download.packages.unity.com/com.unity.scriptablebuildpipeline/-/com.unity.scriptablebuildpipeline-2.1.5.tgz),
  SHA-1 `8cf66f134cb3f8a955d489173bfd88b3df4f8bf0`.
- Unity package sources declare the Unity Companion License. They were reviewed
  for field layouts and loader behavior; their implementation is not copied,
  translated, executed or included in the plugin.
- [Bob Jenkins' SpookyHashV2](https://burtleburtle.net/bob/hash/spooky.html)
  is public domain. The bounded long-input Python fingerprint implementation is
  original GPL-3.0-only code using that published algorithm. It adds no native
  runtime dependency.

## Observed loader

The original settings declare Addressables 2.3.1 and one direct local binary
catalogue location with no dependency hashes. The complete binary catalogue has
1,512 bundle request records. All select native local-file loading.

Of the 351 bundles with qualified standard textures, 350 have a zero catalogue
CRC. The builtin-assets bundle contains six engine textures and has an active
nonzero CRC. A second nonzero CRC belongs to an unedited monoscripts bundle.
The builtin-assets source cannot be safely edited as an independent bare bundle.

The ordinary bundle CRC is CRC32 over the concatenated expanded UnityFS storage
blocks. Its computed original value matches the original catalogue. The catalogue
fingerprint matches the original long-input, little-endian, zero-seed SpookyHashV2
result. These are format-integrity fields, not license or authenticity checks.

## Native write boundary

`NoSleepBuiltinPackage` owns exactly four files together: the builtin bundle,
`catalog.bin`, `catalog.hash` and unchanged `settings.json`.

Pixel edits retain the native bundle structure. The writer calculates the new
nonzero CRC, updates only this bundle's CRC and physical-size fields in the
catalogue, and recalculates `catalog.hash`. All unrelated catalogue bytes and
loader settings remain exact. CRC checks remain active; remote/dependent
catalogue loaders and mismatched fingerprints are refused.

The actual SDK host imported and edited all six builtin textures, exported all
four files, freshly verified pixels, catalogue CRC and fingerprint, and checked
unchanged originals. Empty export was byte-identical. Synthetic tests cover
native batch order, source mutation, output aliasing, catalogue cycles and graph
budgets. The fingerprint matched 220 owned inputs against a separate native
reference, plus the original catalogue. No game or Unity assembly was run.

These are functional and provenance facts, not a guarantee of publication rights
in game content. The main application's public-release audit remains separate.
