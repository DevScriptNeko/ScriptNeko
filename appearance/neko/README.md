# Neko — Complete appearance package

All files are directly in this directory:

- 7 HTML pages: index, translator, editor, editor_stats, editor_access, login,
  my_projects; these also include their forms and popups.
- plugins.html and appearance_settings.html: global-settings partials.
- theme.css: main stylesheet; layout, components, dark mode, mobile,
  plugin appearance and page-specific rules.
- overlay-editor.css: browser-overlay appearance (PiP and separate window),
  including translation, navigation and settings fields; change colors through --ov-* tokens.
- native-overlay.css and native-overlay.json: Windows native-overlay theme,
  selected independently in its settings; [guide](../../docs/NATIVE_OVERLAY_THEMES.md).
- header-head.svg is the original head-only web mark, preserved byte for byte
  as recorded in docs/licenses/assets.json. The current static/favicon.svg is
  byte-identical to the registered logo-transparent.svg (SHA-256
  0105f28432c935d63f2e0ef9941738cd368cd69fb6b08a37423ccd58a59ab277):
  the complete cat with its gamepad and purple background. Navigation, first
  run and the browser tab use this static full logo. The same owner-supplied
  artwork and terms apply.
  logo.svg retains the supplied vector source; logo-mascot.svg supplies the
  splash illustration. scriptneko-mascot.png is the same verified mascot raster
  used by the Windows splash screen.
- nekogif4.gif is the fixed animation for selected game files. The library scan uses only a progress bar.
- nekogif1.gif, nekogif2.gif and nekogif3.gif rotate on project loads in each tab.
  The first paint uses a GIF. Reduced motion selects the quieter sleeping cat
  (nekogif4.gif). The original nekogif.gif remains available to older themes.
  The bundled theme never loads the legacy loader SVGs, reproducible from the
  supplied neko-loading-source.svg with `python tools/derive_neko_loading.py`.
- neko-sidebar.png and neko-topbar-sakura.png: separate default Sakura graphics
  (cat/garden and header branches). Manifest `default_images` declares sidebar/header slots;
  restoring defaults in the GUI uses these same assets.
- InterVariable.woff2: local Inter font; its SIL OFL 1.1 license is in Inter-LICENSE.txt.
- template.json: API 4 manifest; README.md: package description.

PNG decorations preserve their alpha channel; CSS masks blend their edges into interface surfaces.
Page/panel backgrounds are CSS built from palette tokens, without a whole-screen bitmap.
The header decoration is smaller on mobile. It neither increases header height
nor intercepts clicks. GUI custom images/colors still replace
defaults; configuration remains part of appearance import/export.
The `sn-sakura-project` layout scales CSS dimensions, fonts and spacing against
a 1440 × 941 reference, retaining proportions on laptops. Shared
`appearance-layout.js` reads optional HTML dimensions before first
paint and updates `--appearance-scale` when the window changes. Up to 1024 px,
touch layout uses native dimensions. No CSS zoom/transform is used,
so popup coordinates and browser zoom behavior remain native.

There are no nested static/templates directories or application JavaScript.
Shared controllers/libraries live in root static/; controllers requiring
Jinja live in templates/runtime/. Views include them through explicit @host/ prefixes.
HTML event attributes invoke these shared controllers.

Edit theme.css directly; no generation/compilation is required.
neko-base/neko-workspace/neko-tools classes and html data-neko-page limit
the relevant CSS sections' scope. Preserve section order and these markers.
Do not copy styles back into HTML <style> blocks.
The stylesheet has a contents list and 15 functional sections. Extend the correct section
rather than appending more overrides. Components use a single descendant
selector; do not duplicate it for html. Set data-theme on html.

appearance_url('theme.css') generates /appearance/assets/neko/theme.css.
Pass parameters to the helper: appearance_url('theme.css', v='2').
Shared script: url_for('static', filename='script.js') → /static/script.js.
/static always serves shared runtime regardless of theme.

Create a new theme by copying this directory and changing manifest id/name.
Preserve controller contracts: element IDs, forms, authorization, plugin SDK
and API data. Verify desktop/mobile, light/dark, popups,
login, guests and translation writes.

[Theme-authoring documentation, including for AI](../../docs/APPEARANCE.md)
