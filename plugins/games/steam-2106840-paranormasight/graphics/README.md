# PARANORMASIGHT: The Seven Mysteries of Honjo

Optional disabled GPL-3.0-only data profile. Install and enable the separately
provided `vn_unity_container` **1.1.0** or later. Plugin API 2 and SDK 2.20
or later are required.

The supplied Windows Steam depot 2106841 / build 20284335 selection contains **19 graphics**
and no dialogue. Nineteen loose sharedassets0 images: six RGBA32 UI/story-indicator textures and thirteen MAIN/TELOP Alpha8 atlases. Alpha8 views keep white RGB and permit alpha-only edits; atlas purpose and game font/runtime behavior are unverified. The explicitly named FOT/LiberationSans SDF font objects are omitted. All six catalog-linked localization bundles and all 35 unresolved StreamingAssets outer files are withheld; neither localization-object semantics nor the unknown outer representation is implemented. Other textures and dialogue remain outside the editable selection.

Every physical input is pinned by complete SHA-256. A different or modified
edition must be qualified separately; keep the fingerprints intact. The profile
uses exact member rules and the exact native player label. Images retain fixed
geometry. RGBA32 permits channel edits; selected Alpha8 atlases keep white RGB
view channels and allow alpha-only changes. No source code or asset is included.

Enable the engine and profile, select the edition root, and import images.
Edit only textures with inline pixel data. Keep PNG dimensions unchanged and
export to a separate directory. Textures with pixels streamed from an external
resource file can be read and exported unchanged. Changing those pixels stops
the export with `stream_write_unsupported` to preserve the external file.
Native changes append selected objects and preserve original opaque bodies,
unselected records, encoded bundle blocks and resource sidecars. The shared host
patch-delta flow applies to exported files. Originals are never edited in place.

Every selected image passed native decode and byte-exact empty/equal export.
Representative edits passed fresh native parsing, exact pixel and opaque-data
preservation checks. Selected images from each included physical source and
each admitted format also passed isolated filesystem host import/edit/export/
reimport and shared-delta application. These checks do not certify game runtime,
loader, font or full-game localization behavior.

This package contains only five inert descriptor/notice files: no Python
entrypoint, game asset, dialogue, binary, key, private path or external dependency.
No game process, model service or user database is required by the profile.
