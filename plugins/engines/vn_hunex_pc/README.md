# HuneX PC localization provider

Independent codecs for the qualified HESL/HESE and HPAC/HPB PC layouts. Original archive, package, text and image codec contracts remain available. The separate compact localization route owns common HPAC, both HPB volumes and the chosen source-language HESL together.

Story text retains source actor calls. Prose UI uses the selected locale's original CSB glyph bank; name-entry labels expose six prose entries while all one hundred functional keyboard/candidate entries remain immutable in each table. Replacement text must use glyphs already present in the source CSB bank.

The new HGTC image route preserves geometry and accepts arbitrary RGBA pixels through reviewed native BGRA promotion. HFNT pages use the reviewed low-nibble-first four-bit luminance/alpha path: pixels must be grayscale and each page may use at most sixteen distinct luminance/alpha pairs. Glyph count, cell geometry and native control metadata remain fixed.

The compact/plain HPB route preserves opaque records and alignment bytes, relocates declared metadata only and enforces the native unsigned 32-bit volume limit. Its greater-than-2-GiB seek and direct-read behavior is qualified only for the SHA-pinned EPHEMERAL executable supplied as a read-only edition witness by the profile. It rejects unreviewed nonzero HLZS transport metadata. Other games require their own native-loader qualification.

Tests cover native import, no-op export, changed export and fresh reread. No game or game DLL was executed. This is offline format/loader qualification, not a gameplay test. Game assets, original executable code and fonts are not distributed with this provider. Implementation is independent; no DRM bypass is provided.
