# Asset provenance register

This register records provenance and the intended terms for specific product
assets. It is not proof that an AI output has copyright or that every possible
third-party claim has been excluded. Imported project content, game graphics
and user uploads are excluded from the product source release.

| Asset | Evidence in current tree | Release status |
| --- | --- | --- |
| `appearance/neko/neko-topbar-sakura.png` | User-supplied PNG, exact SHA-256 and integration instruction recorded in `assets.json`; used unchanged for the light/dark default header | Integration authorized by the project owner; exact creation history and third-party rights are not independently established by this record |
| `appearance/neko/neko-loading-source.svg` and its animated and static derivatives | User-supplied illustration and instruction to use it for project loading, with exact hashes and the derivation helper recorded in `assets.json` | Integration authorized by the project owner; the illustration's creation history and third-party rights are not independently established |
| `appearance/neko/nekogif.gif` | User-supplied GIF, preserved byte for byte and used for project loading; its exact hash is recorded in `assets.json` | Integration authorized by the project owner; creation history and third-party rights are not independently established |
| `appearance/neko/InterVariable.woff2` | Byte-identical to official Inter commit `353b61b9f4430d5f420d56605a6e7993e0941470`; local OFL notice also byte-identical | Pinned upstream font and notice verified; retain OFL terms |
| `appearance/neko/scriptneko-mascot.png` | Byte-identical copy of `tools/launcher_assets/scriptneko-mascot.png`, the verified raster derivative of the owner-supplied vector mascot | Same provenance and terms as the verified mascot derivative below |
| `appearance/neko/neko-sidebar.png` | Same dated owner statement; cat/garden decoration | Origin statement recorded; same GPL scope; retain the original PNG as the available editable raster source |
| `appearance/neko/neko-topbar.png` | Same dated owner statement; sakura decoration | Origin statement recorded; same GPL scope; retain the original PNG as the available editable raster source |
| `examples/themes/plum/scriptneko-mascot.png` | Byte-identical copy of the verified launcher mascot raster | Same provenance and terms as the verified mascot derivative below |
| PNG/SVG assets in themes/examples/tests | Individual per-file hashes and paths in private audit ledger | Review each; synthetic fixture status or ownership must be supported, not inferred from its directory |

Inter font source: [pinned official file](https://github.com/rsms/inter/blob/353b61b9f4430d5f420d56605a6e7993e0941470/docs/font-files/InterVariable.woff2),
352,240 bytes, SHA-256
`693b77d4f32ee9b8bfc995589b5fad5e99adf2832738661f5402f9978429a8e3`.
The [pinned OFL notice](https://github.com/rsms/inter/blob/353b61b9f4430d5f420d56605a6e7993e0941470/LICENSE.txt)
matches local SHA-256
`262481e844521b326f5ecd053e59b98c8b2da78c8ee1bdbb6e8174305e54935a`.
Comparison receipt: `inter-upstream-comparison.json` in the private audit artifacts.

## Recorded owner statement — 23 October 2026

The project owner answered the provenance question for the ScriptNeko logo and
cat/sakura decorations: **“They were created for me / in conversations with AI”**
(English translation of the owner's statement). This trusted project instruction
supplies the origin statement missing in the initial audit. In the context of
the owner's GPL project policy, the listed first-party PNGs are offered under
GPL-3.0-only **only to the extent the owner holds licensable rights**. This does
not invent exclusive copyright in wholly generated expression, transfer another
party's rights, or license the ScriptNeko trademark. The machine-readable record
is [assets.json](assets.json).

| Distributed file | Bytes | SHA-256 |
| --- | ---: | --- |
| `appearance/neko/scriptneko-mascot.png` | 71083 | `1135f6d019dcdc9b40cf7d2bdd395a84052c222b55215077972577a98625f878` |
| `appearance/neko/neko-sidebar.png` | 2380573 | `d6a4af741cdf28e249d183bb964036e35eecdd075b5bae1c5535bc3376026ab7` |
| `appearance/neko/neko-topbar.png` | 1528319 | `d6fb1c1faafaeb06bab8f148b6ca861431bcd1155f2aac3e4e923bb6ec1980c4` |
| `examples/themes/plum/scriptneko-mascot.png` | 71083 | `1135f6d019dcdc9b40cf7d2bdd395a84052c222b55215077972577a98625f878` |

The two mascot PNG copies above derive from the separate owner-supplied vector
logo recorded on 26 October, not from the earlier raster logo statement.

An older private generation manifest from 2026-10-11 documents the use of the
built-in `image_gen` tool for earlier Sakura illustrations and later ornament
revisions. Its image hashes **do not match the currently distributed sidebar
and topbar**. It is historical evidence, not a creation receipt for the current
bytes; it must not be presented as one. The source tree also records later
user-supplied AI design references. Exact model, prompt, creation date and the
complete reference chain for each current PNG have not been reconstructed.
Private reference images, prompts and personal filesystem paths stay private.

No contrary rights claim or proprietary game-asset source has been identified
for the two decorations or the replacement mascot copies. The origin-register omission is resolved by the owner's
statement, with the limits above. If a later rights conflict is identified,
replace the affected image with an independently created or appropriately
licensed alternative and update this hash-bound record. Do not carry this
statement over to changed image bytes without review.

For a verified asset, record the creator, creation/source date, source URL or
private creation receipt, license, modifications and SHA-256 of the distributed
file. For generated assets, also record the tool and whether uploaded references
were used. Do not publish private prompts, images or personal data as evidence.

Do not infer a GPL grant for unlisted artwork solely from the application's root license.
If an asset cannot be cleared, replace it with an owned or correctly licensed
alternative before publishing. Preserve font and third-party artwork terms
separately from the application's code license.

## New vector logo — 26 October 2026

The project owner supplied `appearance/neko/logo.svg` and confirmed that it is a new logo created for them / with AI. The original vector bytes are retained as preferred source: 41,288 bytes, SHA-256 `fb32278916e76f73e263b5a4a1952245b419be183296c2cd644f21025ee5c1fe`, viewBox `0 0 1000 966`. The SVG consists only of vector paths; no scripts, event handlers, fonts, external references or embedded raster images were found. Its full-canvas purple background is part of the supplied artwork.

This statement applies to the new vector asset independently of the earlier PNG statement. It is offered under the project owner's GPL-3.0-only policy only to the extent of their licensable rights, without an exclusive-copyright assertion for AI output or a trademark grant. The exact model, creation date and complete reference chain are not established. Deterministic raster/icon derivatives must retain the unchanged SVG, conversion instructions and hash-bound provenance. The existing mascot PNG and cat/sakura decorations retain their separate records above.

The user separately requested removal of only the opaque outer white canvas. `python -B tools/derive_brand_logo.py` reproduces `appearance/neko/logo-transparent.svg`; `--check` verifies it. The exact inner rounded contour becomes the purple background and the outer-white paint is removed; the other 29 original paths remain unchanged. Both SVG files retain viewBox `0 0 1000 966`. Full- and half-scale pixel checks preserve all interior pixels, including the white cat, and find no exterior leaks.

| Transparent display source | Bytes | SHA-256 |
| --- | ---: | --- |
| `appearance/neko/logo-transparent.svg` | 41012 | `0105f28432c935d63f2e0ef9941738cd368cd69fb6b08a37423ccd58a59ab277` |

The Windows icon is reproduced offline with `node tools/build_launcher_assets.cjs` and checked with `--check`, using the locked development Playwright/Chromium. It renders the complete transparent display viewBox without cropping, recoloring or stretching. This build-time tool adds no application runtime dependency. The recorded toolchain is Node 24.19.0, Playwright 1.63.0 and Chromium 153.0.8010.12.

| Derived file | Bytes | SHA-256 |
| --- | ---: | --- |
| `tools/launcher_assets/scriptneko-icon.png` | 40288 | `ea898dd4e198cb30624f809288362594d2b929fb9e3d99f7412dae5bfd4a3627` |
| `tools/launcher_assets/scriptneko.ico` | 40370 | `3e834e9883dd67b38e4ec399e0b8d0c8b492af64a3ddea84703885c207893395` |

`tools/launcher_assets/PROVENANCE.json` binds the unchanged original SVG, transparent display SVG, both conversion helpers, 512 × 512 raster and seven PNG-backed ICO sizes (16, 24, 32, 48, 64, 128, 256). Exterior pixels are transparent; opaque white artwork inside the logo remains white. The same conditional GPL and trademark limitations apply to these derivatives.

### Splash illustration

The supplied reference uses the same closed-eye mascot as the new vector logo. `python -B tools/derive_brand_logo.py --variant mascot` reproduces `appearance/neko/logo-mascot.svg` (36,700 bytes; SHA-256 `52ec780425a90699028d50730eae1b7bfabf826474bb84fa3284969d9f9251fb`). It retains the exact 29 interior paths and original viewBox while omitting only the canvas and purple tile. The original and menu SVGs remain unchanged. Independent render comparisons preserve the mascot's RGBA pixels and all white interior details. The native build renders this illustration to PNG and crops only its transparent padding, keeping the aspect ratio and original vector preferred source.

The generated splash raster `tools/launcher_assets/scriptneko-mascot.png` is 71,083 bytes, SHA-256 `1135f6d019dcdc9b40cf7d2bdd395a84052c222b55215077972577a98625f878`. Chromium renders 1024 × 1024; locked Pillow 12.3.0 crops alpha-zero bounds `[126,160,915,859]` to 789 × 699. This copies interior RGBA pixels without resampling or recoloring. The native splash uses an aspect-preserving contain fit. Both vector variants, renderer/helper versions, bounds and all raster/icon hashes are bound by `tools/launcher_assets/PROVENANCE.json`. No runtime image or font dependency is added.

## Web-header mark — 26 October 2026

The project owner supplied `head.svg` and confirmed that it is their logo or
artwork prepared for them, including with AI. The supplied file has 33,557 bytes
and SHA-256 `495710c9e683d9bc98f30c31395ee5e0d0d5e5dd68829c8aa92787da093e91bf`.
Its distributed, editable vector form is `appearance/neko/header-head.svg`:
33,403 bytes, SHA-256 `98df3835906b4f702025c3d363098188624cc4232cec9c0df249649c77cd5886`.
Only the XML declaration and external SVG 1.1 DOCTYPE were removed. All 18 path
elements, their transforms and paint, and the `0 0 1000 1000` viewBox are retained.
No script, event handler, external resource, font or embedded bitmap is used.
White interior details are preserved; the outside canvas is transparent.

This mark replaces only the web workspace header mark. The full login logo,
launcher and patcher icons retain their separate vector source and provenance
above. The complete editable header SVG is included with the application source.
The same conditional GPL-3.0-only policy applies to the extent of the owner's
licensable rights, without an exclusive AI-copyright claim or a trademark grant.
Exact model, generation date and complete reference history are not established.
# Owner-supplied sidebar decoration — 1 November 2026

The owner requested the desktop file `sakura2.png` as the default lower sidebar
decoration. It is distributed unchanged as `appearance/neko/neko-sidebar-sakura.png`;
its size and SHA-256 are recorded in `assets.json`. Its PNG alpha is preserved.
This instruction authorizes integration into this local build. Exact creation
history and third-party rights have not been independently verified; this record
does not assert an unconditional public-distribution clearance.
