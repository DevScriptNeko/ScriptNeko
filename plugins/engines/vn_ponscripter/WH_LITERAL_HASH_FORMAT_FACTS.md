# Explicit WH literal-hash grammar

This independently implemented extension is GPL-3.0-only. Existing MIT notices
remain in `LICENSE`; the additional GPL terms are in `GPL-3.0.md`.

The exact configuration is `variant: "umineko-wh-en-literal-hash-v1"`,
`encoding: "utf-8"`, `source_language: "en"`. It uses the same codec identity
and version as the original strict grammar, which remains available unchanged.
The snapshot binds the selected variant. Both accept LF and CRLF declarations.

The engine author's [WH text parser at commit
1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/PonscripterLabel_text.cpp)
checks exactly six following hexadecimal characters before recognizing a
hash color directive; a nonmatching hash follows the ordinary text path. The
file header credits Ogapee and specifies GPL-2.0-or-later. The corresponding
`ScriptHandler.cpp`, `Fontinfo.cpp` and `COPYING` were also inspected. These are
primary format/dispatch facts, not an implementation copied or translated into
this plugin. No game code, resources, key table or executable transform is used.

The new configuration admits non-color, non-escape hashes as prose. Existing
color directives and reviewed hash escapes remain opaque retained tokens.
Replacements cannot introduce either kind of control; full reparse verifies
stable keys, control structure and every unselected source byte. Unknown
speed/format/variable syntax remains refused. This is an explicit grammar
choice, never first-success parsing or automatic source normalization.

Owned fixtures check CRLF, mixed-ending duplicate declarations, literal hashes,
retained colors/escapes, control injection and cross-variant snapshot rejection.
Actual edition qualification and runtime behavior are separate requirements.

## Snapshot, declaration and target-work guards

The guard-only package1.3.1 update retains both explicit configurations, Format
API1 and the existing format/codec identity and1.0.0 version. It adds no text
role, archive variant, raster transformation, runtime operation or dependency.
The combined scenario module uses GPL-3.0-only contribution terms, with the
original MIT notice retained in LICENSE and GPL-3.0.md terms available.

Rendering captures typed immutable document/raw/unit/private-state identity
before caller config callbacks. Config is materialized once into exactly three
known builtin string values. Target mappings are materialized once: exact known
string keys, no duplicates, at most100000entries, exact strings at most1000000
characters. The monotonic sum of changed target lengths cannot exceed the64MiB
text-work budget, and is charged before content scanning or output construction.
Projected character and final encoded UTF-8 output limits remain separate.
All no-op/output verification uses private canonical bytes, config and targets;
caller document mutation is rejected. No caller Mapping is revisited later.

The primary ScriptHandler.cpp command lexer lowercases ASCII command names and
recognizes colon separators. Its string parser closes double quotes at the next
double quote or newline, without a backslash escape. The guard retains one exact
lowercase whole-line LF/CRLF textgosub label declaration and refuses additional,
casefolded, malformed, dynamic, comment-tail, conditional or colon-separated bare
forms. Quoted strings, comments, labels/variable references, native marked text
and its formatting are not commands. Marked native text resumes code scanning
after a raw click/page marker, retaining caret continuations as marked text.
Unmarked tokens can also stop at click markers; they are never skipped wholesale.
The unmarked underscore click-ignore flag persists across skipped whitespace,
multibyte text and variable-name reads as in the primary lexer. Actual quoted
command arguments remain opaque, whereas a leading quote in native unmarked
text is not treated as an argument-string boundary. Ambiguous conditional caret
scopes mentioning the reserved command are refused instead of inferring whether
the caret is a condition argument or a conditional text token. An ambiguous
unquoted reserved-token use
requires separate review; this guard does not infer a complete command grammar.
Source bytes and the existing English line/control-key projection are unchanged.

Owned regressions cover one-time mapping reads, config/target callback mutations,
opaque text/quotes/comments/formatting and real colon commands, strict target
types/counts, early aggregate-work refusal, projected/UTF-8 limits and exact hash
variant/BOM/CRLF/empty-key behavior. All46existing tests remain unchanged. No new
cancellation API is introduced by this guard-only update. Actual current-source
script and host qualifications are separate, and older archive/image proofs
may be reused only with their unchanged execution-source pins.
