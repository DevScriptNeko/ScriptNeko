# WILL: A Wonderful World

Optional, disabled-by-default profile for the exact inspected Windows English
files associated with Steam app **588040**. Original files must match every
SHA-256 fingerprint. Depot ownership and build provenance are not certified.

## Qualified scope

| Feature | Coverage |
| --- | --- |
| English prose | 4,184 contextual entries, including 3,151 dialogue contexts |
| Native speaker links | 2,624 entries linked to 16 explicit native role codes |
| Bundle images | 636 positive-size textures across generic and English bundles |
| Root native textures | 174 images in the original assets/resS pairs |
| Loose rasters | 24 original PNGs |
| Total images | 834, including 142 exact native Crunch textures |
| Public image views | 1,222 mip/tile views |
| Native export | Original bundle prefixes, actor tables and opaque data retained |

Requires the `vn_unity_container` provider containing the WILL codecs and
the qualified native Crunch helper. **The helper currently targets Windows
x64; Linux Crunch support has not been qualified.** The
three-file story package derives role ownership from the original `DIALOG`
and level tables. Codes such as `wl`, `ci` and `lw` are native identities;
the profile does not invent human-readable aliases or infer speakers from prose.

## Editing

Only the English localization `msgstr` values are editable. The game's PO
dialect permits inner unescaped quotation marks; the codec preserves original
message IDs, contexts, comments, technical font/configuration values and BOM.
Inline game controls must remain unchanged. Native TextAsset lengths and bundle
directories are rebuilt around changed text.

Image replacements retain their dimensions and mip/tile identities. BC1/BC3
edits must use original block palettes. BC7 edits require reusable original
blocks or supported exact two-colour blocks. An unrepresentable image is
rejected rather than silently changed. Crunch edits preserve native BC1/BC3
blocks and entropy-pack them without another lossy RGBA compression pass.
Native format 28/29, mip counts and CRN userdata are retained. Modified streamed payloads are appended;
original resource prefixes and unrelated objects remain intact.

## Remaining gaps

- The original English PO continuation at
  `STRINGS.DIALOG.CONTENT.0028_10` has an unterminated quoted line. Its entire
  record remains unchanged and produces an explicit warning.
- 32 zero-size native font-texture placeholders contain no drawable image;
  they remain unchanged. Actual atlas images are included.
- Human display-name aliases, other-language prose, font/glyph semantics,
  animation timelines and actual in-game acceptance have not been qualified.
  No game was launched during tests.

This is a tested partial profile, **not complete game support**.

## Verification and provenance

All 4,184 editable prose entries passed a growing-target native export and
fresh reparse with speaker identities preserved. Every selected image passed
full decoding and exact empty export. All 142 Crunch payloads also passed
native-block unpack/entropy-pack/unpack equality with checksums, geometry,
mips and userdata preserved. Representative native pixel edits cover every
nonempty bundle and both root asset groups. Mixed ordinary/Crunch changes
preserve all unselected image hashes and complete original resource prefixes.
A real ScriptNeko host import, simultaneous text/Crunch-image export and
fresh reimport also passed, including exact selected pixels and native speakers.
The entire profile passed a real host import of all 834 images and 4,184 prose
units, followed by an empty export with all 60 physical files byte-identical.

The implementation is independent GPL-3.0-only code using ScriptNeko's existing
SDK. The separately licensed public Unity Crunch component and original
exact-block extension are documented in the engine's
[native helper notes](../../../engines/vn_unity_container/native/README.md).
No game resources, game code, decryption keys or executable modifications
are included. The inspected local loader uses the ordinary Unity bundle-offset
API; original leading bytes are retained, not decrypted or removed. Runtime
compatibility and legal permission to redistribute a particular user's patch
remain outside this qualification.

Technical format references:
[Unity 2017.4 bundle offsets](https://docs.unity3d.com/2017.4/Documentation/ScriptReference/AssetBundle.LoadFromFileAsync.html),
[Unity 2017.4 texture formats](https://docs.unity3d.com/2017.4/Documentation/ScriptReference/TextureFormat.html).
