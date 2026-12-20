# Ace Attorney Investigations Collection

The qualified Windows Steam build uses Unity 2022.3.17f1 and Addressables 1.21.19. The recipe pins every required source file by SHA-256. Other builds need separate qualification.

## Supported assets

| Asset | Verified scope |
| --- | --- |
| English messages | 667 native documents, 105,731 editable literal fields |
| Images | All 9,163 nonempty Texture2D records, 11,193 mip/tile views |
| Native output | One inseparable package of 83 files and 78 native groups |
| Runtime identities | UnityPlayer.dll, settings.json, GK12.exe and global-metadata.dat remain unchanged |
| Character association | Unresolved; no speaker assignments are generated |

The overall game profile remains partial because native dialogue-to-character association is not established. Command names, numeric ranges, record indices and dialogue prose are not sufficient evidence.

## Native text

GK1 uses native uint32 message records. GK2 uses its Collection-specific XOR-encoded UTF-16 records. Command headers, operands, record metadata, alignment and opaque suffixes remain protected. Unknown command layouts fail closed.

Observed operand widths come from the pinned Collection-specific [GK1](https://github.com/Aclios/AAIC-GK1-Script-Converter/tree/96c9129de004ad3976dee35bf9e81cd360ed83a5) and [GK2](https://github.com/Aclios/AAIC-GK2-Script-Converter/tree/158aae30ec424acd65949687400e6ae99f696e88) converters. Their MIT notice is in `licenses/aclios-aaic-MIT.txt`. The tools were inspected as format references and were not executed. The three empty GK1 documents remain available; five noncanonical GK2 empty/control-only objects stay protected by exact payload fingerprints.

## Native images

Supported formats are Alpha8, RGB24, RGBA32, BC1, BC3, BC7, RGB565 and ARGB4444. Changed BC and packed16 images become lossless RGBA32 in the native game files. Alpha8 retains white-RGB mask semantics; RGB24 remains opaque. Unchanged images and complete no-op exports remain byte-exact.

Frame identities, geometry and every unselected mip/tile remain stable. The intermediate compact carrier exists only inside the SDK workflow and is never written into a game bundle.

## Catalogue and source closure

Use the complete installation folder, including the four runtime identity files. The package maintains every enabled native CRC and bundle size. Originally disabled CRCs remain disabled. Changed option records append to the original catalogue extra-data prefix, with only their certified entry offsets updated. Unrelated rows and native hash/cache-key fields remain preserved.

Native rebuilding preserves original resource prefixes and appends changed payloads. Output files can grow substantially. The SDK's existing 16 GiB aggregate native export limit still applies.

## Qualification evidence

The real normal-SDK test imports every image and document, exports all 83 files unchanged, then edits 232 images and every editable text field together. Fresh native inspection verifies all 667 documents, selected and unselected image views, every enabled CRC, runtime identities and original source hashes. The SDK also byte-verifies all 9,830 public members against their expected results.

The durable receipt is `.artifacts/game-profile-coverage-20261106/aai-resume/complete-all-assets-sdk-host.json`. Forty owned regression tests cover the component codecs, metadata guards and complete mixed-package fixture. The metadata tables use bounded SHA-pinned admission with LF/CRLF portability.

No game executable was run or transformed. Original resources are not included in the plugin or reports. Source binaries remain read-only. Runtime font coverage and native speaker association are outside the certified scope; this technical evidence does not guarantee legal permission for every form of distribution.
