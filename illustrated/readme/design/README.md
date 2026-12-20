# Artwork for the repository overview

Run `node illustrated/readme/design/render.js` from the repository root with the locked JavaScript dependencies and Playwright's Chromium installed. The script writes the two covers, seven buttons, six section icons, editor view, JSON editor close-up and twenty-two gallery thumbnails under `illustrated/readme/`. This is a maintainer task. The editor does not run this renderer.

## Inputs and licensing

The HTML and CSS layouts and original vector decorations are part of ScriptNeko under GPL-3.0-only. Codex assisted in adapting the project's documentation and the supplied README layout. The renderer uses the site's cat with a gamepad from [logo.svg](../../../tools/manual-site/assets/logo.svg), decorative paths from the [user manual](../../../docs/user-site/index.html) and the bundled Plus Jakarta Sans typeface under its [SIL Open Font License](../../../tools/manual-site/assets/JAKARTA-LICENSE.txt).

The [illustrated handbook](../../README.md) explains the fictional projects, simulated services and original demonstration artwork. The editor appears on its own. Each thumbnail in [gallery.json](gallery.json) links to a full-size view in the main README. The renderer frames the [JSON editor](../../screens/json-map.png) at its original scale, excluding the dimmed area behind the dialog.

The [in-game overlay illustration](../luna-trailer.png) is a still supplied by the project owner from the [ScriptNeko trailer](https://www.youtube.com/watch?v=ycCpbX0tPII). It depicts the LunaTranslator integration. The current Windows controls may differ. The thumbnail fills the card, and the full-size link preserves the original 2572 × 1405 frame.

The [library](../steam-library.png) uses the project wizard and a controlled Steam list. The four names and coverage labels come from the [compatibility list](../../../docs/en/getting-started/game-compatibility.md). The file counts and local match are simulated. The two import thumbnails focus on the selection controls. Open them to see the full wizard.

See the [asset attestation](../../../docs/licenses/ASSET_PUBLICATION_ATTESTATION.md) for Sakura artwork in screenshots.

Playwright renders these files from local inputs. It does not contact YouTube, Discord or Ko-fi.
