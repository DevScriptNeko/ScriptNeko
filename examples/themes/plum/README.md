# Plum — Working example of two themes

Copy this directory to `appearance/plum/` without overwriting an existing package.
Restart your own test instance. Select **Global Settings → Appearance →
Plum** and refresh. In native-overlay options, select **Refresh
themes → Plum** at the bottom; web/native selections are independent.

The package has web API 4 with DOM contract 2 and native CSS API 1. HTML explicitly
includes Neko pages; two web stylesheets import its presentation through
relative asset URLs. This is a deliberate dependency on bundled Neko,
not an implicit fallback. The logo is a local presentation asset. No controller,
library, transport or JavaScript is copied.

Included editor/access pages explicitly reference four base Neko assets:
`InterVariable.woff2`, `project-share.css`, `editor-actions.css` and `neko-sidebar.png`.
The Jinja macro uses `url_for`, preserving installation prefixes. Other
assets, including palette, logo and overlay, belong to Plum. There is no automatic
search in another package for missing files; undeclared files still
return 404. The font is not copied; its license stays in Neko.

`theme.css` changes the main palette, `overlay-editor.css` changes the browser-window
color, and `native-overlay.css` changes the Windows palette. The latter does not
import web CSS: it has a separate token parser and inherits missing values
from native Neko.

To redesign HTML, replace an include with your own page while preserving the DOM
contract and host initialization. You can also start from Neko presentation files;
do not copy application `static/`. Your own layout requires CSS,
mobile and keyboard verification; static validation does not assess design quality.

Before installation, from repository root:

```text
python tools/check_themes.py --root examples/themes --require-contract
python tools/check_native_overlay_themes.py --root examples/themes
```

Working-example test: `pnpm exec playwright test tests/test_themes_ui.cjs`.
It uses temporary data, real HTTP/writes, 320/390/1280 px,
light/dark, modals, file drawer and browser overlay.
It does not install the example into the owner's active application.

Author contract: [APPEARANCE](../../../docs/APPEARANCE.md),
[native CSS](../../../docs/NATIVE_OVERLAY_THEMES.md).
