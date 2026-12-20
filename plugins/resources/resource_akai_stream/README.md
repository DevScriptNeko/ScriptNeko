# Success HD Unity stream codec

Original GPL-3.0-only adapter for CPU-readable native raw stream records. The initial raw codec uses the existing ScriptNeko SDK, Pillow and the separate vn_unity_container:unityfs-plain archive codec. Each SHA-256-pinned source profile has an independently qualified Unity 2020.3.43f1 layout. Selection requires exactly one texture, one stream, offset zero, one mip, RGB24 or RGBA32 and at most 15 trailing alignment bytes. Other layouts require their own codec and validated geometry.

The image projection exposes tiles of at most 1536 by 1536 pixels in top-left display coordinates. A native edit replaces the corresponding bottom-up rows without changing the stream length, object metadata, format, dimensions, unselected pixels or trailing padding. RGB24 does not accept a replacement with an alpha channel below 255.

The ordinary UnityFS carrier is responsible for preserving the serialized object node. See [Unity bundle documentation](https://docs.unity3d.com/Manual/assetbundles-file-format.html). A static metadata check found a single-string AssetBundle.LoadFromFile signature for the local editions. Text manifests retain original build metadata and may be stale after editing. No checks are patched or disabled. Runtime acceptance and separate user redistribution rights remain unverified.

## Fixed planes

The combined English profiles also use the fixed-stream carrier and texture-planes codec. Descriptors pin the container SHA-256, byte ranges, dimensions and format. The stream carrier preserves gaps and checks each replacement length. Alpha8 encodes white pixels with editable alpha. RGB24 and RGBA32 use raw channels. Each stored mip is a distinct image plane. Changing one level does not regenerate the others.

BC1 and BC3 preserve unchanged blocks byte for byte. The encoder tries the original endpoints and RGB565 candidates and verifies every decoded output pixel. An edit that cannot be reproduced exactly is rejected. This is a conservative encoder and can reject a block even when an exhaustive search could represent it. DXT5 also requires a representable alpha palette.

The metadata audit used [UnityPy](https://github.com/K0lb3/UnityPy) as a local inspection tool. The provider has no UnityPy dependency. See the [block compression reference](https://learn.microsoft.com/en-us/windows/win32/direct3d10/d3d10-graphics-programming-guide-resources-block-compression). No game data or third-party decoder source is bundled here.
