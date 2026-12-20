# Coffee Talk 2 CSV components

Disabled, independent GPL-3.0-only qualification components. The dialogue CSV
adapter reads the `Standard` column and writes only `Polish`, preserving the
remaining native fields. A separate explicitly LF-delimited UI adapter reads
`English` and edits `Polish`; CRLF record delimiters are not qualified. Both
require pinned schemas and conservative control-token-preserving edits. A
separate configuration helper can append a Polish entry to a caller-pinned
JSON document.

The isolated package codec requires an explicit English-to-Polish context and
opt-in. Empty exports leave settings unchanged. An actual edit is accepted only
when every exposed UI field has a nonblank, control-preserving Polish target,
and no unexposed UI row contains another translation. The package revalidates
replacements through the relevant field writer before changing any outputs.
This conservative readiness gate is not evidence of the game's fallback logic.

No profile registers these components for a game. The UI parser's precise
runtime semantics, game language selection, font coverage, all graphics,
runtime behavior and complete host integration are not certified. Existing
data must not be modified in place.
No game code, graphics, dialogue or other copyrighted assets are included.
