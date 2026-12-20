# Homicipher English argument adapter

## Profile 1.2.0

Select **Homicipher - English dialogue, display names, controls and artwork** for the pinned Windows Steam package. The previous recipe remains available. The ScriptNeko providers are `resource_homicipher_en` and `vn_tyrano_electron`. The icon codec uses the bundled ICNS helpers in `vn_nknoevl_extra`.

The English projection covers 2,313 editable fields across 253 files. There are 1,913 scene fragments, 358 interface and credit fragments, 40 default strings and two mode labels. Dynamic expressions keep each variable reference in place. The 26 name defaults include the player name. Use short names to fit the original controls. Entered names and puzzle solutions remain under player control.

The 1,780 speaker links use the same local `sf.Cxx` keys as the editable defaults. A continuation retains its slot, a clear removes it and conditional paths must agree before the slot can continue. Anonymous displays, title cards, input prompts and narration retain no speaker. The dictionary, puzzle glyph IDs, encoded words and choice routing are protected.

The archive exposes 1,896 graphics with 1,911 editable frames and tiles. Preserve original image dimensions and icon alpha. Changed JPEG pixels are stored as opaque PNG under the original member path for the Electron 7.1.2 loader. The configuration GIF uses the existing PNG promotion codec. The ICO mask, ICNS metadata and mirror sizes are retained. The source archive is byte-identical on no-op export. Runtime layout, fonts and playback in the game have not been tested.

The adapter uses the existing ScriptNeko host, [Electron ASAR format documentation](https://github.com/electron/asar#format) and [TyranoScript project](https://github.com/ShikemokuMK/tyranoscript) as references. It reads inert text arguments, never runs game scripts, and contains no exported game assets.

## Earlier profile 1.1.0

Original GPL-3.0-only implementation for ScriptNeko. Use with the exact Homicipher Steam Windows profile. The adapter parses UTF-8 data and never executes TyranoScript or JavaScript. Public syntax references include the [Tyrano tag guide](https://tyrano.jp/tag/) and the [ASAR format](https://github.com/electron/asar). The existing ScriptNeko Tyrano provider handles the container separately. No third-party implementation, game script or original dialogue is included.

Editable spans are direct English text parameters or quoted fragments around a constrained dynamic name expression. Arguments with duplicate text attributes are refused except the qualified numeric marker preceding a final display value. Boundaries, whitespace, name references and all other bytes survive editing unchanged. The renderer reparses the entire result and checks identities, values and actor slots. It rejects changes that could introduce command delimiters or alter expression quoting. Replacements must retain a nonempty value and use typographical quotation marks when ASCII quotation would conflict with native syntax.

A slot comes only from a preceding known character macro within a local contiguous dialogue block. The ordinary language variants and a continuation marker preserve that slot. Unknown commands, labels and branch boundaries clear it. Dynamic or anonymous roles stay unlinked. Slot identifiers are not proofs of static display names. This is a partial translation surface.

Review the rights for the specific installation and intended publication separately. Relevant references include [Polish copyright law, articles 74–75](https://eli.gov.pl/eli/DU/1994/83/ogl) and [Directive 2009/24/EC, articles 5–6](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32009L0024). No blanket permission to redistribute a modified work is assumed.
