# The Expression Amrilato — base dialogue and WebP graphics

Disabled, exact-source data profile for Steam app 1044490. Version 1.3 requires
RenPy provider 1.31. It selects 9,652 proven editable base fields (including
204 menu choices), 4,124 native actor links and 9,214 WebP images. Optimized
native TranslateSay statements are included. A census of all 53 base RPYC
files confirmed that the 19 unselected files have no editable dialogue fields.

Sixteen names come from literal Character declarations in the original
01define.rpyc member, inside the SHA-256-pinned script archive. The member's
own SHA-256 is retained with the mapping. These names resolve 4,106 actor-linked
lines; the other 18 keep their original aliases. Dynamic names and external
VNDB identities are not guessed. Native translation-context tags are removed
from display names; runtime locale translation of those names is not executed.
Only UI speaker metadata changes. Export retains native actor identifiers and
ordinary RPYC bytes, with no custom envelope or game-code execution.

All 9,652 editable fields passed a grown-text native round trip. Inactive
compiled slots and provenance trailers stay unchanged. Separate tl/ locale
branches, generated text, fonts and audio/video are outside this recipe.
Runtime acceptance and rendered glyph support require separate tests. WebP
edits retain canvas geometry and use lossless VP8L. No game resources, game
code, keys or executable expressions are included.

## Complete selected native-host verification

Version 1.3.0 was verified across every asset selected by this exact
recipe: 34 native dialogue documents,
9,652 editable fields, 4,124 native actor links,
and 9,214 images (9,214 decoded views).
Every one of the 3 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (34 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native literal character names resolve 4,106 actor-linked lines.
Unresolved roles retain source aliases. No external identity is inferred.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.

## Source languages and optional openings

Choose the recipe for English, Japanese, Simplified Chinese or Traditional Chinese. Each recipe captures the same three Steam archives and selects the matching script branch.

In the patch creator, add a prepared opening at `scriptneko-amrilato/op.webm` or `scriptneko-amrilato/tl/jp/op.webm`. Keep the original VP9 geometry, Opus audio and frame timing. The installer merges approved openings into the exported RPA.
