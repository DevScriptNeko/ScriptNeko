# Tokyo Dark — dialogue, native speaker links and PNG graphics

Profile 1.6 adds the nonempty television-scene choice in both languages. It
requires the installed descendant selector to resolve to the same unique XML
element as the pinned direct path. Both slots now expose 7,090 text fields.

Profile 1.5 resolves 93 additional speaker assignments per locale from the
authored railway worker label. Both locales have 5,532 speaker assignments.
The native label is preserved when editing its dialogue.

Profile 1.4 adds seven English and six Japanese scene fields containing
brackets, angle brackets, carets or vertical bars. Edits retain the original
symbol sequence. Both locales now expose 7,089 fields and 5,439 source-backed
speaker assignments. Sixteen symbol-containing credit lists in each locale and
three videos with visible on-image text remain outside this profile.

Profile 1.3 adds 408 fields per locale that precede child elements. Export
edits only the leading text span and preserves child XML and intervening
whitespace. Verified totals are 7,082 fields with 5,433 source-backed
speaker assignments in English and 7,083 with 5,434 in Japanese.

Profile 1.2 also supports multiline fields. Edited fields retain their
original number of line breaks and the original XML representation of each
separator. Combined native export and fresh read verified 18 new English and
3,239 new Japanese multiline fields, a source-linked line and a PNG edit in
each locale.

Profile 1.1 also exposes plain text from statically verified scene, choice,
interface and credits display routes. English has 6,656 editable fields and
5,409 speaker assignments. Japanese has 3,436 and 2,764 respectively. Both
profiles passed a combined text and PNG edit, fresh native read and a
byte-exact no-op across 1,800 source files. Existing 1.0 profiles retain their
original identities.

Optional data-only exact Windows profiles for English and Japanese. Enable
`vn_tokyo_dark_selected` and `resource_loose_raster`. Select the existing
source language slot. The profile imports one locale and exports back to the
same slot.

The source-backed speaker projection uses only direct native dialogue calls
with an unambiguous literal XPath into the game's name table. Named leaves
remain byte-preserved. The English slot exposes 5,854 dialogue leaves with
4,931 speaker links. The Japanese slot exposes 2,885 with 2,490 speaker links.
The 1,797 exact PNG files were previously qualified by decode and byte-exact
no-op. In both locales the complete profile imported, exported without byte changes, and passed a combined text/PNG edit with fresh speaker and pixel reimport.

Generated dialogue, font coverage and in-game loading remain unverified.
The profile ships no game assets and does not execute game code.

### Optional shared save-slot labels

The story XML is English. The two save-slot labels are stored in shared Construct data.js, so the translated labels also appear when the game is set to Japanese. The Japanese XML is outside this recipe.

The stock-relative installer has a bounded PNG editing scope. Both native PNG versions must contain at least 64 KiB, and the original must supply enough bytes for the final residual block. Files outside these bounds are rejected before patch data is written.

### Optional short sign PNGs

Two exact sign PNGs can be installed from stock using fixed-length lossless PNG output. Edits that do not fit inside the original byte extent are rejected. Other graphics retain the inherited transport limits.

### Audited short PNG previews

Includes English dialogue, shared save labels and three prepared movie windows. For the 492 listed PNGs, keep the original dimensions and alpha. Indexed images also keep the original palette. Prepare and accept the native preview before export. The preview refuses edits that cannot be encoded losslessly within the original file size. Other PNGs are available in the previous English or Japanese recipes.
