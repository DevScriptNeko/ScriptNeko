# Kanon

This profile pins the English Windows edition from Steam app 2850310 (VNDB v33).
Enable this profile and the optional LUCA engine provider.

The optional English, Japanese and Simplified Chinese chapter-title profiles
are for new projects. Enable one Kanon profile at a time when using installed
game detection, since all editions use the same pinned files. Existing project
workspaces keep their original recipe. Re-enable the original profile before
resuming an unfinished import created with it.

It reads 38,001 English text units and provides 15,262 speaker links from native
voice tables. Variable-length text exports relocate local jumps, calls between
files and bookmark offsets. Source controls and original voice data are retained.

The complete archive census covers all 31 PAK files. The recipe exposes all
1,700 game CZ images plus 143 separate indexed CZ2 font atlases. All 143 EVENTCG
layers use a separate contract that keeps their auxiliary values byte exact,
including the 98 layers with nonzero auxiliary values. Native headers,
dimensions, crop data, layer links and raw XXH64 integrity checks are preserved.
The auxiliary field's precise semantic name remains unresolved; export does not
change it.

Font atlas edits preserve the complete constant-RGB alpha palette, native geometry
and resource identities. Coverage must use representable alpha values. Adding
glyphs, changing font metrics or redistributing original fonts is outside this
profile. The three font-information archives, two non-CZ PARTS tables, movies,
audio and unrelated native members remain unchanged.

Qualification combines the existing complete text/image SDK proof with the
new all-143 EVENTCG native proof, full-canvas equality checks, the all-143 font
proof and a final byte-exact no-op of all 22 physical recipe inputs. All 31
original PAK hashes were rechecked. The plugin includes no original game
resources. Native gameplay remains unverified; games were not launched.

See the engine's `KANON_IMAGE_FACTS.md` for pinned primary format references and
the intentionally narrow write contracts.
