# Ace Attorney Investigations Collection

Enable the optional profile and Unity container provider. The English profile 3.1.0 requires provider 1.66.0 and ScriptNeko SDK 2.25.0 or later.

| Asset | Verified scope |
| --- | --- |
| English messages | 729 documents, including the two first-case bundles, and 112,342 editable fields |
| Native graphics | 9,163 nonempty Texture2D records and 11,193 mip or tile views |
| Native output | 85 source files handled together with the original catalogue and four runtime identity files |

Select the complete Windows installation. The recipe checks exact source SHA-256 fingerprints. Store and build identifiers are unverified, so the catalogue records the distribution as unknown. Other builds require their own source qualification.

Preserve image dimensions and native dialogue controls. Exported edits to supported compressed and packed image formats use lossless RGBA32. Export maintains native catalogue sizes and enabled CRC checks. The host's 16 GiB native export limit applies.

In the combined test, an unchanged export preserved all 85 files exactly. A mixed export changed all 112,342 fields and 232 representative images. A fresh read verified those edits, untouched mip and tile pixels, the catalogue, and original file fingerprints.

The previous 3.0.0 recipe remains available for existing workspaces. Dialogue-to-character associations, other message locales, and in-game rendering remain outside the qualified scope. The profile descriptors ship under GPL-3.0-only and contain no game assets or keys.
