# Conservative MGScript source-text experiment

This disabled Plugin API 2 provider selects a single language from explicit `OutputLine`/`OutputLineAll` source literals. It wraps the unmodified `vn_mgscript` 1.0 source lexer, bundled as `base_mgscript.py` under its MIT license in `LICENSE-MGScript.txt`. The guard, registration and separate game-profile data use GPL-3.0-only. No game code or resources are included.

Only standalone output calls are admitted. Text is omitted when it contains line breaks, suspected control punctuation, URL patterns or Unicode control, format and line-separator characters; the same constraints reject changed targets. These heuristics may exclude normal translations and **do not prove that all controls or game semantics are understood**. Empty and equal edits preserve the source exactly; a changed literal leaves surrounding source and the other selected language's literals intact. The original game files are not accessed by the codec.

Sources are limited to 512 KiB. Cancellation is checked immediately before and after bounded lexing/base parsing and during subsequent token inspection; the bundled parser does not poll during its individual tokenization pass. It is not an immediate-interrupt guarantee. Compiled MG, loaders, engine code, font support and execution are outside this provider.
