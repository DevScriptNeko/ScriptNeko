# Aokana EXTRA2 — selected native graphics

Optional GPL-3.0-only data profile. Requires ScriptNeko SDK 2.23.0 and
`vn_unity_container` 1.8.0. Both plugins are disabled by default: install and
enable the Unity codec plugin and enable this profile in Plugin Settings.
Later Unity plugin versions must still provide the archive and image codecs
at the exact versions specified in `profiles.json`.

This exact SHA-256-pinned Windows source exposes six streamed raw Texture2D
objects and their original mips. Four additional objects with font/atlas names
and two unsupported objects are excluded. The six selected images have not been
visually assessed for localization usefulness; one has a name suggesting UI.
No description of image contents or complete game coverage is implied.

All six previously passed native decode, empty/equal no-op, individual changed
rebuild, fresh native parsing and opaque-data preservation as part of a tested
ten-image cohort. A complete host/no-op/edit/fresh/delta test covered that
ten-image cohort; selection of six has a separate synthetic host test. The
external dependency/loader and actual game runtime are not certified. Fonts,
dialogues, scripts, other assets and nonmatching editions remain outside scope.

Export to a separate directory and preserve image dimensions. Mips are independent;
editing one does not regenerate others. Keep backups before testing in a game.
No game resources, assets, code, binaries, keys or fonts are shipped here.
