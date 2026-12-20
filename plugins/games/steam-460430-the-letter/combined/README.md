# The Letter — Windows Steam profiles

Target: exact local Steam app 460430, Unity 2019.3.6f1. Enable the Unity provider
1.16.0 or later and the Letter SQLite provider 1.1.0 or later. Select English as the source.
No game code, original assets or keys are included.

## Scenario and graphics profile

- 52,977 native XML fields across 253 TextAssets: 52,629 spoken lines with native
  speaker names, 116 questions and 232 choices. No speaker is invented for choices.
- All 1,420 English SQLite UI/journal values, including the 19 fields with bold
  tags, native line breaks or an email address. Their formatting/address packets
  are preserved exactly. Other language overlays remain unchanged.
- 1,173 positive game Texture2D objects and 1,710 mip/tile views across 59 bundles
  and three loose asset/resource pairs. All 23 empty records remain untouched.
- Arbitrary BC1/BC3 color edits use exact native RGBA32 promotion. RGB24 retains
  opaque alpha. Mip geometry, texture flags, source names and unrelated data stay fixed.

The real SDK host changed every admitted XML and English UI field together with eight images
covering all four native families in both loose and bundled storage. Reimport
verified all texts, source actors, changed pixels and 1,702 unchanged image views.
All 72 required files were byte-identical on a no-edit export. Every positive
image separately passed native decode and exact empty/equal no-op; each of the
62 graphics groups also passed native edits and fresh mip/pixel verification.

Branch consequences, voice identifiers and other XML attributes are preserved.
Ordered `[i]`, `[/i]`, `[b]`, `[/b]` dialogue style tokens are protected. UI bold tags,
line breaks and the original email address are also protected. Texture views use
top-left editor coordinates and invert the native bottom-up rows on write.

## Loader and scope

The graphics graph requires all 65 native graphics files and four unchanged
loader/manifest files. The reviewed local loader uses its original one-argument
`LoadFromFile` call; no checks or loader code are patched. Original resource
prefixes, native packed blocks and unrelated objects are retained.

Forty stock Unity textures in `unity default resources` are engine resources,
not this game's gallery; they stay read-only. The other stock resource archive
contains no Texture2D objects. Fonts, custom rendering, animation semantics and
actual game execution remain unverified. Other installed builds require separate
qualification. The older UI-and-graphics subset remains available for its edition.

[Steam edition](https://store.steampowered.com/app/460430/)
