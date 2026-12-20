# NekoNovel: reviewed native text and image routes

This disabled-by-default provider supplements `vn_nknoevl`. Profiles must select
the exact native variants and source fingerprints; it is not a script or DLL
interpreter. It includes quoted scene labels, direct message boxes, gallery
page labels, system XML, one-frame CUR RGB editing and opaque JPEG-to-PNG
promotion for the pinned NekoNovel DirectX loader.

Scene rendering preserves commands and native placeholders. System XML retains
the font field and formatting tokens; document types/entities and new format
escapes are rejected. The SDK and package guards reject changes outside the
selected literals. CUR edits retain native alpha, hotspot and AND mask.

The JPEG route reuses ScriptNeko's own GPL-3.0-only metadata-preserving promotion
implementation. It requires opaque output and preserves bounded original JPEG
APP/COM metadata and post-EOI bytes in inert PNG metadata. It does not interpret
those opaque suffixes. The source pixels of all 32 affected originals matched
their exact EOI prefixes. All 315 installed JPEG edits passed native archive
export and fresh pixel verification.

`nkpack-spooled` selects the ordinary zlib/UTF-8/backslash NKNOEVL wire format
with a separate 1 GiB temporary-disk preparation budget. Individual native
members and uint32 offsets retain the legacy bounds. Original bytes, unrelated
members, source/replacement SHA checks and cancellation are preserved. No
legacy/global memory or archive limit is widened.

The native renderer route was inspected without executing code. It passes the
resource buffer and its size directly to D3DXCreateTextureFromFileInMemoryEx;
the selected profile pins Engine.dll and d3dx9_40.dll as read-only dependencies.
[Microsoft API and supported formats](https://learn.microsoft.com/en-us/windows/win32/direct3d9/d3dxcreatetexturefromfileinmemoryex).

Independent format implementation and synthetic tests: GPL-3.0-only. No game
assets, DLL code, key material or upstream closed implementation are included.
The profile documents runtime/font/layout limits separately.
