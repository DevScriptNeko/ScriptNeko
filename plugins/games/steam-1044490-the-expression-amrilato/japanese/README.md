# The Expression Amrilato — Japanese branch

Optional data-only profile for the exact local Windows file set associated
with [Steam app 1044490](https://store.steampowered.com/app/1044490/). Enable
`vn_renpy_container` **1.29.0** or newer and select Japanese as the project
source language. If both profiles are enabled, select the Japanese profile
explicitly in the wizard. Its dialogue rules select only the original
`tl/jp` branch.

- **Dialogue** — 10,796 editable literal fields in
  42 compiled members.
- **Characters** — 4,042 fields retain one of
  15 authored speaker identifiers.
- **Graphics** — 9,214 editable WebP images, rebuilt losslessly
  with their original canvas geometry.

A Windows host test imported the complete selected profile and preserved all
three native files byte for byte after no-op export. It also changed a named
Japanese line and one WebP, then reread both changes and the same speaker.
All original inputs remained unchanged. Unsupported fields, generated text,
other language branches, fonts and runtime behavior are outside this test.

No game assets or executable entrypoint are included. See LICENSE.
