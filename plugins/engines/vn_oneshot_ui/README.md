# OneShot desktop resource formats

The Windows edition is qualified by exact SHA-256 pins for the executable,
script bundle, internal font settings, translated label tables and external
note templates. Game software and packaged scripts are never executed.

The installed executable contains the same internal table path as the
first-party [native table loader](https://github.com/elizagamedev/mkxp-oneshot/blob/87819a0f6613befaf295eb0d6a09c19e29931e47/src/i18n.cpp#L161).
Physical target row order is the index. The 52-row local header maps the first
entry to an empty sentinel; the other labels are editable. The
[settings menu](https://github.com/elizagamedev/mkxp-oneshot/blob/87819a0f6613befaf295eb0d6a09c19e29931e47/src/settingsmenu.cpp#L126)
passes values to C format functions, so the codec preserves the ordered
placeholder signatures. These sources are GPL-2.0-or-later. The codec uses
independent parsing and writes ordinary native data.

The installed `Puzzle_Safe` Ruby source reads each note as UTF-8, writes its
content to an external document and appends the current numeric game variable.
The editor exposes the note body while preserving exact edge whitespace and
line count. Original texts, executables and runtime libraries are not included.
