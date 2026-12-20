# Eliza: explicit English dialogue subset

Optional disabled GPL-3.0-only data profile for a local Steam-labelled Windows
app 716500 source. Enable the separate `vn_zachtronics_text` 1.0 provider (SDK 2.23).
Both archive/format references use provider 1.0.0. The complete source SHA-256
must match. Do not remove the fingerprint to force another edition to match.

The recipe selects speaker, continuation and choice literals from zero-based
column 2 (the third field) of
the twelve-field headerless `Content/script.csv`. Logical record keys remain
stable. Explicit role labels provide speaker context; continuation and choice
rows infer no character or gender. Commands, voice references, the other nine
columns, unselected records, quoting and line endings remain intact. Ordered
formatting controls, including paired underscores, must survive every edit.
Ambiguous controls stay opaque; empty or control-changing targets are refused.

Choose the exact game root and import dialogue assets. Export into a new
directory. This profile does not overwrite original game files; shared patch
and apply flows consume the exported output and provide their own backups.
Native qualification covered all 4,950 selected units, byte-exact no-op and
equal-source export, one changed unit and all selected units changed together,
short/65,536-character/underscore boundaries, fresh import and shared delta
reconstruction. Every byte outside the selected cells was preserved. This
does not establish game-runtime acceptance or complete-game coverage.

UI lookup/fallback strings, email bodies, textures, voice semantics, fonts,
language-menu entries and game-runtime acceptance are not covered. No executable
was run. No game resource, story text, key or third-party implementation is
distributed. Optional VNDB identity is [Eliza v26262](https://vndb.org/v26262),
also cross-checked against the [publisher](https://www.zachtronics.com/eliza/).
The Steam label does not authenticate a depot/build or establish asset rights.

The provider uses independent GPL code and ScriptNeko's own CSV helpers. Public
role/column/underscore interface facts were checked against an author-owned
Unlicense tool at revision 6b57a3a379abc40e89831e6c1911fb67394909a6;
its implementation and generated resources are not included. No publisher
permission or legal guarantee follows from those facts. Assess your rights
before distributing localized resources or patches.
