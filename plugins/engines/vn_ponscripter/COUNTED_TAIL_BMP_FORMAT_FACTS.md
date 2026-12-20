# Explicit counted-tail BMP image variant

`vn_ponscripter:bmp-counted-tail2` version1.0.0 requires the exact configuration
`variant: "bmp-birgb24-counted-tail2-v1"`. This is a separate GPL-3.0-only
adapter, not a relaxation or fallback in the standard raster reader.

Primary format references are Microsoft's [BITMAPFILEHEADER](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/ns-wingdi-bitmapfileheader)
and [BITMAPINFOHEADER](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/ns-wingdi-bitmapinfoheader)
documentation. Their published structure facts establish the known fields,
positive-height bottom-up RGB layout and DWORD-aligned rows. No Microsoft or
game implementation was copied. The existing host image-library notices apply;
there is no added dependency, runtime, key or executable transform.

The observed exception is exactly two opaque bytes after a 40-byte-DIB,
uncompressed24-bit pixel array, counted by the image-size hint. Their meaning is
unknown. Admission requires zero reserved/palette fields, offset54, exact file
length and dimensions within fixed budgets. Only a private copy's size hint is
corrected for the public SDK raster delegate. Native encoding restores that
hint and verifies the entire header and two trailing bytes remain exact.
Row padding and native geometry remain unchanged; alpha edits are refused.

Owned fixtures and separately fingerprinted native checks establish technical
round trips only. No original image, game code or borrowed parser is included;
there is no game-runtime or redistribution-rights certification.
