# Distant Memoraĵo — Japanese branch

Optional data-only profile for the exact local Windows file set associated
with [Steam app 1591490](https://store.steampowered.com/app/1591490/). Enable
`vn_renpy_container` **1.29.0** or newer and select Japanese as the project
source language. If both profiles are enabled, select the Japanese profile
explicitly in the wizard. Its dialogue rules select only the original
`tl/jp` branch.

- **Dialogue** — 16,121 editable literal fields in
  30 compiled members.
- **Characters** — 3,556 fields retain one of
  8 authored speaker identifiers.
- **Graphics** — 2,106 editable WebP images, rebuilt losslessly
  with their original canvas geometry.

A Windows host test imported the complete selected profile and preserved all
three native files byte for byte after no-op export. It also changed a named
Japanese line and one WebP, then reread both changes and the same speaker.
All original inputs remained unchanged. Unsupported fields, generated text,
other language branches, fonts and runtime behavior are outside this test.

No game assets or executable entrypoint are included. See LICENSE.

## Native Japanese names in version 1.1.0

The exact Japanese branch assigns the eight authored Japanese display names to
all 3,556 original speaker references. The source mapping uses the native lookup
keys, including their translation context. Existing scripts and WebP projection
stay in scope. The original recipe remains registered for existing workspaces.
Seven intro and ending movies have text burned into video frames and are outside
the recipe. No original dialogue or image assets are bundled.
