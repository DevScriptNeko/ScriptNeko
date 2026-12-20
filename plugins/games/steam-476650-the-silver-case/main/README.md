# The Silver Case

This disabled-by-default recipe requires the Unity container engine and an exact match to the verified Windows Steam installation (App ID 476650). Select English or Japanese as the project source language. Export applies message edits to that language while preserving the other language. Identical duplicate rows share a single edit.

The editable scope is 5,568 English and 5,568 Japanese messages, all with native names, and 892 textures. Texture edits retain dimensions, native pixel format, and stream layout. Block-compressed graphics may reject pixels that cannot be represented within the existing block modes.

Sixteen conflicting duplicate keys remain outside the editor. The package also contains one unsupported HDR texture and 14 placeholders. Other TextAssets and runtime behavior are outside the verified scope. Tests used local files and checked byte-identical no-op exports and joint message and texture edits. The package contains code and recipe metadata only.

## Prepared English MovieTextures

Choose the English 2.2 recipe. Capture the original `resources.assets` with its sidecar. Use paths below `scriptneko-the-silver-case/video/` in the patch creator. Preserve the native Theora picture timing and all original Vorbis audio pages. The installer merges approved movies into the exported Unity file.
