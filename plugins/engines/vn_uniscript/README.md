# UniScript provider

Original adapter for the plain native BUSTAFELLOWS tables. The decoder's public wire layout and the installed scene command metadata were inspected locally. The provider reads the user-supplied native glyph map and name table. It does not execute or distribute the game assembly, and it exports the assembly, names and scenario byte-identically.

Only the pinned Windows variant is qualified. No licensing or authentication mechanism is altered.

## One-based references

Reimport native sources for the corrected speaker metadata. The decoder uses
one-based message IDs. The editor keeps zero-based physical row keys. All
profiles now reserve 433 non-dialogue IDs including phone keys, scene
selectors, achievement, glossary and item metadata. Invalid control changes
are rejected in both the text editor and native package writer. A direct
voice role is editor metadata only. Phone text uses a separate database
in the static phone profile.
