# External VA11 scripts, independent implementation

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This is a narrow GameMaker game-dialect integration, not a reader/compiler of
GameMaker bytecode or `data.win`. It uses only the public ScriptNeko SDK and
local host-supplied bytes. Explicit configuration:
`{"variant":"va11-bracket-utf8-v1"}` for `vn_gamemaker:va11-txt`.
`vn_gamemaker:loose` is the existing public SDK single-file transport.

## Primary facts and gate

Sukeban's developer wrote the
[2018-10-22 devlog](https://sukeban.moe/index.php/2018/10/22/n1rv-ann-a-devlog-1-moving-forward/)
describing the external text workflow: bracket commands/labels, native speaker
decoration, manual wrapping anchors and lip-stop commands. This independently
written parser uses those syntax facts, confirmed by local redacted statistics.
No third-party program, game code, script body, character table or original
asset is included. The article is referenced, not reproduced or adapted as code.
It does not license distribution of the game's scripts or a translation.

Only strict UTF-8 with optional BOM is accepted. Commands in uppercase bracket
syntax and `#` wrapping anchors remain byte-for-byte unchanged and are never
evaluated. A native color-decorated speaker label is retained outside editable
spans; its original name is context, not a translated command argument.
Whitespace at literal edges, line endings, labels and all opaque fields survive.
Malformed/unsupported bracket lines remain entirely opaque with diagnostics.
Keys use physical line and anchor ordinals, including empty spans, so clearing
a literal cannot shift later identities. Longer, shorter, empty and Unicode
targets are supported; targets cannot introduce brackets, wrapping anchors,
control characters, physical newlines or new edge spacing. Writer reparses the
source and result rather than trusting caller-supplied span offsets.

Limits: 16 MiB source, 128 KiB physical line/target, 4096 characters per tag,
100000 literals and 250000 command/anchor tokens, with cooperative cancellation.
No-op returns identical original bytes. Synthetic tests do not contain game text.

Fonts, display width, automatic wrapping, other external dialects, translations
inside command arguments, GameMaker FORM/STRG/CODE relocation, executable
patching and acceptance by a running game are outside this scope. See the host's
`docs/development/game-plugin-rewrite/LEGAL_AND_SOURCES.md` and
`GRY2_SOURCE_GATES.md` for publication limits and unresolved rights.
