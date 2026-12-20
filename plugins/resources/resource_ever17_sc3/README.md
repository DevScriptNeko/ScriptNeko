# Ever17 supplementary SC3 UI codec

Read and edit the exact Windows build 18121027 startup messages and selection
labels. Startup text uses independently qualified Japanese glyph ordinals.
Keep unknown glyph markers intact. Scene selection labels retain their ASCII
shape and width. A source scan identified native text layout and menu calls.
The game's display and locale-switch behavior have not been tested.

The package reuses ScriptNeko's GPL-3.0-only bounded SC3 index and token parser.
It contains independent glyph facts, source code and fingerprints.
