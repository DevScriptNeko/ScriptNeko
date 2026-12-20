# MGScript source literals and loose rasters

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Independent source-text codec, not a Unity engine replacement or a compiled MG
writer. Standard UTF-8 `OutputLine` / `OutputLineAll` signatures are taken as
format facts from the authors' [scripting guide](https://wiki.07th-mod.com/developer/scripting/on-scripting/)
(reviewed 2026-10-22). No guide prose, game dialogue, decompiled game assembly,
compiler or third-party implementation is included in this package.

Config pins `outputline-source-v1` and language `en` or `ja`. The lexer preserves
comments, function arguments, flow, speaker labels and unselected language text.
It edits selected constant literals only; dynamic expressions are retained with
a diagnostic. The script is never executed. Unknown call signatures or binary
inputs fail. Empty, shorter, longer and escaped Unicode literals are supported.

Loose images use the existing public host raster and single-file codecs, with
their bounds and integrity contracts. No external request is made by this plugin.

Higurashi Onikakushi has loose source/image candidates, but an editable source
does not prove that the game will run it instead of compiled/cache files. **MG
bytecode compilation, Unity containers, runtime acceptance and font glyphs are
not certified.** These are separate work; no guessed bytecode patching is used.
Profiles must say precisely whether they cover loose PNG or source text, and
must not advertise complete native dialogue installation on that evidence.

This independent code and synthetic fixtures are MIT licensed. Game assets and
third-party sources remain subject to separate rights. See the host's
`docs/development/game-plugin-rewrite/LEGAL_AND_SOURCES.md` before publication.

The registered compiled contracts also cover the exact Rei (1941110) and Hou+ (2491040) Windows source sets. Their native compiler and runtime argument counts were independently compared. Hou+ permits the two explicitly verified additional binary logical operations only under its own contract. The existing contracts retain their earlier math-operation limit.

All 24 Rei and 19 Hou+ compiled scripts passed native no-op, full length-changing text edits in each language, and exact preservation of the other language. Rei source speaker fields are empty. Hou+ has 1,101 explicit source speaker labels. The two data recipes select the separately qualified graphics sources and expose only literal OutputLine fields.
