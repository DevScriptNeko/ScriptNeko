# Explicit CSV role literals

Optional GPL-3.0-only provider for ScriptNeko SDK 2.23. Disabled by default.
The optional Eliza profile is qualified for its exact script fingerprint and
explicit literal subset. No game files or story text are included.

`vn_zachtronics_text:role-column-literals` 1.0.0 reads explicit headerless,
comma-delimited UTF-8 tables. Its recipe pins the field count, role column, text
column, admitted literal roles and neutral roles. Logical record numbers produce
stable keys; records outside the role list stay opaque. Speakers are literal
role labels; neutral roles do not infer a character or gender.

Only the selected cell changes. Commands, sound references, other language
columns, original quoting, BOM and line endings remain exact. Empty/equal exports
return the original bytes. Ordered markup and control tokens, including paired
underscore markers, must survive; ambiguous markup remains unselected. Empty,
whitespace-only, invalid Unicode or control-changing targets refuse.

Limits are 8 MiB native input/output and aggregate target bytes, 100,000 logical
records, 64 columns and 65,536 characters per selected literal. The render path
captures a typed document before caller mappings and verifies a fresh projection.
The separate `vn_zachtronics_text:loose` 1.0.0 archive reference uses the existing
public SDK single-file contract with an explicit `member_name`.

Interface facts were checked against the author-owned
[Eliza parser at a pinned revision](https://gist.github.com/CyberShadow/681c0792d30e959a14c511869ef65d20/6b57a3a379abc40e89831e6c1911fb67394909a6).
That source declares the Unlicense. It informed role/column/underscore facts;
its implementation, generated graphs and game data are not shipped. CSV wire
and capture helpers reuse ScriptNeko's own GPL code. No publisher permission or
legal guarantee is inferred from the public tool.

UI lookup keys, fallback-language slots, emails, graphics, voice mapping, fonts
and game runtime acceptance require separate evidence. This provider does not
add a language to the game's menu or change its executable.

The optional cumulative Eliza recipes add exact French and Japanese story and UI codecs. The Japanese compiled installer accepts the full 1,900-file project or the exact four-file selection. Only script.csv, strings.csv, icon.png, and proxy_scrollbar.tex can change in the compiled installer. For the French recipe, select only the four files listed in its description when building a compiled installer.
