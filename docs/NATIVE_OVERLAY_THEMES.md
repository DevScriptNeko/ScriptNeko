# Native overlay CSS themes — API 1

In the native Windows window, open **Settings → Theme** and choose Neko or Neko Light. Changes apply immediately, including while a translation is unsaved. Controls are not recreated; text and undo history remain. Selection is stored locally per server/project/actor ID alongside overlay preferences and does not change the global web theme.

Neko uses native rounded surfaces, purple accents, a white divider at 50% of the text-layer opacity between source and translation without extra labels, and option cards. Buttons, checkboxes and sliders retain keyboard support. Arrow keys and Home/End adjust sliders. Theme changes do not replace the editor or reset its draft.

**Refresh themes** rescans folders and rereads CSS without restarting. **Restore style** restores the font, size and text colors from the current CSS. Custom values for these five fields are remembered separately per theme. Opacity, visibility, geometry and window behavior remain user preferences and survive theme changes.

## A new theme in two files

Create `appearance/my-overlay/native-overlay.json`:

```json
{
  "id": "my-overlay",
  "name": "My overlay",
  "api_version": 1,
  "css": "native-overlay.css"
}
```

Add `native-overlay.css` alongside it:

```css
:root {
    --accent: #c4b5fd;
    --native-background: #181321;
    --native-settings: #211a2d;
    --native-speaker: var(--accent);
    --native-focus: var(--accent);
    --native-font-family: "Segoe UI";
    --native-font-size: 17pt;
    --native-content-padding: 16px;
}
```

Press **Refresh themes**. The package needs no Python, JavaScript, HTML, installer or full application `template.json`. These two files can also accompany an existing appearance package. `id` must match the folder name, start with an ASCII lowercase letter and contain lowercase ASCII letters, digits, `_` or `-`. Neko supplies omitted defaults.

Validate without opening a window: `python tools/check_native_overlay_themes.py`. Optional `--root path` checks a collection outside `appearance`. Invalid packages return 1; valid collections return 0.

## Supported CSS contract

Tkinter/GDI has no browser layout engine. The adapter uses [tinycss2](https://doc.courtbouillon.org/tinycss2/latest/api_reference.html) to parse CSS and maps the following tokens to native controls and text rendering. This is an explicit CSS subset.

Supported constructs: `:root` blocks, comments, custom-property declarations, cascading declarations, `!important` and `var(--local-variable)`. Write font names as one quoted string. Font sizes use points (`pt`), matching native settings; spacing uses pixels (`px`).

| `--native-…` token | Purpose/range |
| --- | --- |
| `background` | Window and active editor background. |
| `settings` | Settings panel background. |
| `card` | Rounded settings-card surface. |
| `text`, `muted` | UI text and supporting messages. |
| `source`, `speaker` | Default source/speaker colors. |
| `copy-background`, `copy-icon` | The light copy outline remains visible without hovering. Only hovering the button fills `copy-background`; `copy-icon` supplies the contrasting vector symbol. |
| `button`, `button-active` | Buttons, header and dropdowns. |
| `border` | Field/control borders. |
| `close`, `close-active` | Close button. |
| `confirm-active` | Active Done button. |
| `selection`, `selection-text` | Text selection. |
| `focus` | Focused field border. |
| `spell-error` | Spelling errors. |
| `trough` | Slider track. |
| `font-family` | Default translation/source/speaker font. |
| `ui-font-family` | Settings and regular-button font. |
| `font-size` | Integer 10–24 pt; default translation size. |
| `header-height` | Integer 32–64 px. |
| `content-padding` | Integer 0–32 px; horizontal content spacing. |
| `text-padding` | Integer 0–24 px; editor and text renderer padding. |

Colors accept opaque CSS Color 3 values such as `#abc`, `#aabbcc`, `rgb(10,20,30)`, `hsl(220,50%,40%)` and `white`. `#010001` is reserved for the Windows transparency key. Separate window layers control alpha; `transparent`, translucent colors and `currentColor` are rejected. Symbol buttons retain the system symbol font.

Unsupported: element selectors, flex/grid, media queries, animations, `@import`, URLs, `calc()`, `var()` fallbacks and variable chains deeper than 32 levels. Helper variables may use any `--…` name, but `--native-` is reserved for documented tokens. Typos, cycles, missing variables and unsupported constructs produce a panel error rather than being silently ignored.

CSS must be UTF-8, remain inside the package and be at most 64 KB. The manifest loads neither executable code nor network files. Invalid packages are skipped. If the chosen package disappears, the overlay falls back to Neko. The overlay process reads CSS locally, independently of the server's theme cache.

## Development and AI contributors

Full example: `appearance/neko/native-overlay.css`. Minimal alternative: `appearance/neko-light/`. Neko's adjacent `overlay-editor.css` serves the separate **browser** PiP; its selectors do not belong in native CSS.

Contract/validation: `native_overlay_theme.py`. Control integration: `src/scriptneko/desktop/renderer.py`; drawing: `controls.py` and `neon_scale.py` in the same directory. Adding a token requires the contract, base CSS, Tk/GDI mapping, documentation and tests. Colors are semantic: do not globally replace identical RGB values that represent different surfaces.

Tests: `python tests/test_native_overlay_theme.py` and `python tests/test_overlay_close.py`. Native-control tests use isolated settings, hide their windows and disable server connections. `test_native_workflow.py` verifies Neko/Neko Light changes during actual HTTP autosave and theme/font persistence after reopening: [Windows evidence](development/R02_NATIVE_RESULTS.md).

During dragging, eight invisible resize handles are not updated individually; they return to their final positions after release. Pure movement retains text and GDI images. Profile real isolated Windows windows with `python tests/native_drag_profile.py`.

Visible text, background, header and active-input layers move in one Win32 batch owned by `src/scriptneko/desktop/window_group.py`. Root movement is not first applied through `wm geometry`, and queued Configure events do not move each layer again. This prevents the background visibly following the text while preserving independent opacity, real editing and undo.

The batch uses [EndDeferWindowPos](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-enddeferwindowpos). Native-wrapper rectangles are captured at gesture start. Resize or source-layout changes invalidate the snapshot and rebuild positions. Header auto-collapse/expansion and preference writes pause during dragging; release performs one reconciliation and position save. Batch errors invalidate the cache and fall back to Tk movement.

Regression coverage: `tests/test_native_window_group.py` and `tests/test_native_rigid_drag.py`. An alpha=0 measurement checks API/event-loop cost and geometry consistency; it does not measure frames actually presented by DWM.

Since E09, transport/controller/renderer/preferences/Win32 have separate modules. See [Native client](development/NATIVE_CLIENT.md) for explicit recovery of older preferences/drafts and [Plum](../examples/themes/plum/README.md) for an author example. Theme selection remains the final section of the scrollable options panel, after behavior settings. Neko's palette, separate opacity and individual colors/fonts are preserved. API 1 requires no manifest migration for existing native themes.
